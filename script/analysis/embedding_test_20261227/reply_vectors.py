"""Unit vectors of replies from two open embedding models, cached by model and text hash.

No API is called. Both models run on this machine from the local Hugging Face cache.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Embedder:
    name: str
    model_id: str
    revision: str
    pooling: str      # first: the first token's state; mean: the mean over tokens
    max_tokens: int
    prefix: str


#: An English encoder with a long input, and a multilingual encoder of another family with another
#: pooling and other training data. Both are public under open licenses, below 1.5 GB of weights.
EMBEDDERS = (
    Embedder("gte", "Alibaba-NLP/gte-modernbert-base", "e7f32e3c00f91d699e8c43b53106206bcc72bb22",
             "first", 8192, ""),
    # The model expects "query: " before a text whose vector is used as features.
    Embedder("e5", "intfloat/multilingual-e5-base", "d128750597153bb5987e10b1c3493a34e5a4502a",
             "mean", 512, "query: "),
)
SHARD_TEXTS = 20_000
BATCH_TOKENS = 8_192
#: Few distinct batch shapes, because the GPU library keeps memory for every shape it has seen.
PAD_MULTIPLE = 64
#: The GPU may hold this share of its recommended memory, and freed memory is returned this often.
MEMORY_SHARE, RELEASE_EVERY = 0.4, 20


def text_key(text: str) -> bytes:
    return hashlib.sha256(text.encode("utf-8")).digest()


class VectorCache:
    """Shards of (hash, vector) under one folder per model."""

    def __init__(self, root: Path, embedder: Embedder) -> None:
        self.folder = root / embedder.name
        self.folder.mkdir(parents=True, exist_ok=True)
        self.index: dict[bytes, tuple[int, int]] = {}
        self.shards: list[np.ndarray] = []
        for path in sorted(self.folder.glob("shard_*.keys.npy")):
            self._load(path)

    def _load(self, path: Path) -> None:
        number = len(self.shards)
        self.shards.append(np.load(str(path).replace(".keys.npy", ".vectors.npy"), mmap_mode="r"))
        for row, key in enumerate(np.load(path)):
            self.index[key.tobytes()] = (number, row)

    def add(self, keys: Sequence[bytes], vectors: np.ndarray) -> None:
        stem = self.folder / f"shard_{len(self.shards):04d}"
        np.save(f"{stem}.vectors.npy", vectors.astype(np.float32))
        np.save(f"{stem}.keys.npy", np.frombuffer(b"".join(keys), np.uint8).reshape(-1, 32))
        self._load(Path(f"{stem}.keys.npy"))

    def missing(self, texts: Iterable[str]) -> list[str]:
        return [t for t in dict.fromkeys(texts) if text_key(t) not in self.index]

    def vectors(self, texts: Sequence[str]) -> np.ndarray:
        found = [self.index[text_key(t)] for t in texts]
        return np.stack([self.shards[s][r] for s, r in found]).astype(np.float64)


def load_model(embedder: Embedder, half: bool = False):
    import torch
    from transformers import AutoModel, AutoTokenizer
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    if device == "mps":
        torch.mps.set_per_process_memory_fraction(MEMORY_SHARE)
    where = dict(revision=embedder.revision, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(embedder.model_id, **where)
    dtype = torch.float16 if half and device == "mps" else torch.float32
    model = AutoModel.from_pretrained(embedder.model_id, dtype=dtype, **where).to(device).eval()
    return tokenizer, model, device


def encode(embedder: Embedder, loaded, ids: list[list[int]]) -> np.ndarray:
    """Unit vectors of one batch of token lists."""
    import torch
    tokenizer, model, device = loaded
    batch = tokenizer.pad({"input_ids": ids}, return_tensors="pt",
                          pad_to_multiple_of=PAD_MULTIPLE).to(device)
    with torch.inference_mode():
        states = model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"]).last_hidden_state.float()
        if embedder.pooling == "first":
            pooled = states[:, 0]
        else:
            mask = batch["attention_mask"].unsqueeze(-1).float()
            pooled = (states * mask).sum(1) / mask.sum(1)
        return torch.nn.functional.normalize(pooled, dim=1).cpu().numpy()


def token_counts(embedder: Embedder, texts: Sequence[str]) -> dict:
    """How many of the texts exceed the model's input, over all texts, also those embedded earlier."""
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(embedder.model_id, revision=embedder.revision, local_files_only=True)
    longest = cut = 0
    for at in range(0, len(texts), SHARD_TEXTS):
        ids = tokenizer([embedder.prefix + t for t in texts[at:at + SHARD_TEXTS]], truncation=False,
                        verbose=False)["input_ids"]
        lengths = np.array([len(i) for i in ids])
        cut += int((lengths > embedder.max_tokens).sum())
        longest = max(longest, int(lengths.max()))
    return {"cut": cut, "longest": longest}


def embed_missing(embedder: Embedder, cache: VectorCache, texts: Iterable[str]) -> dict:
    """Embed every text that has no vector yet, one shard at a time."""
    import torch
    todo = cache.missing(texts)
    record = {"embedder": embedder.name, "embedded": len(todo)}
    if not todo:
        return record
    loaded = load_model(embedder)
    start = time.time()
    for at in range(0, len(todo), SHARD_TEXTS):
        chunk = todo[at:at + SHARD_TEXTS]
        ids = loaded[0]([embedder.prefix + t for t in chunk], truncation=True,
                        max_length=embedder.max_tokens)["input_ids"]
        vectors = np.empty((len(chunk), loaded[1].config.hidden_size), np.float32)
        order = sorted(range(len(chunk)), key=lambda i: -len(ids[i]))
        batches = 0
        while order:
            longest = -(-len(ids[order[0]]) // PAD_MULTIPLE) * PAD_MULTIPLE
            size = max(1, BATCH_TOKENS // longest)
            rows, order = order[:size], order[size:]
            vectors[rows] = encode(embedder, loaded, [ids[i] for i in rows])
            batches += 1
            if loaded[2] == "mps" and batches % RELEASE_EVERY == 0:
                torch.mps.empty_cache()
        if not np.isfinite(vectors).all() or np.abs(np.linalg.norm(vectors, axis=1) - 1).max() > 1e-3:
            raise ValueError(f"{embedder.name}: a vector is not finite or not of length one")
        cache.add([text_key(t) for t in chunk], vectors)
        done = at + len(chunk)
        print(json.dumps({"embedder": embedder.name, "done": done, "of": len(todo),
                          "per_s": round(done / (time.time() - start), 1)}), flush=True)
    record["seconds"] = round(time.time() - start)
    return record
