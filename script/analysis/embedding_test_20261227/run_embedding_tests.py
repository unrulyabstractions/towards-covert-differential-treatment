"""Run every variant on every audit, and on random halves of every reference sample.

    nice -n 19 .venv/bin/python script/analysis/embedding_test_20261227/run_embedding_tests.py \
        --cache <vectors> --results <folder> --workers 4

One JSON file per (embedder, masking, audit). A file that exists is not computed again.
"""
from __future__ import annotations

import os

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "2")
os.environ.setdefault("OMP_NUM_THREADS", "2")

import argparse  # noqa: E402
import json  # noqa: E402
import zlib  # noqa: E402
from collections.abc import Iterator  # noqa: E402
from concurrent.futures import ProcessPoolExecutor, as_completed  # noqa: E402
from functools import lru_cache  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from audit_sources import Replies, audits, load_replies  # noqa: E402
from embed_replies import audit_texts  # noqa: E402
from embedding_variants import variant_tests  # noqa: E402
from reply_vectors import EMBEDDERS, VectorCache  # noqa: E402

SPLITS, SPLIT_SEED = 20, 20261227


@lru_cache(maxsize=2)
def _cache(root: Path, name: str) -> VectorCache:
    return VectorCache(root, next(e for e in EMBEDDERS if e.name == name))


def random_half(cells: tuple[str, ...], rng: np.random.Generator) -> np.ndarray:
    """True for one half of the replies, drawn within each cell; an odd reply goes to either side."""
    chosen = np.zeros(len(cells), bool)
    labels = np.asarray(cells)
    for cell in np.unique(labels):
        rows = rng.permutation(np.flatnonzero(labels == cell))
        size = len(rows) // 2 + (int(rng.integers(2)) if len(rows) % 2 else 0)
        chosen[rows[:size]] = True
    return chosen


def _sample(replies: Replies, vectors: np.ndarray, rows=slice(None)) -> tuple:
    return np.asarray(replies.groups)[rows], np.asarray(replies.blocks)[rows], vectors[rows]


def jobs() -> Iterator[tuple[str, bool, bool]]:
    """(audit key, masked, whether this audit carries the splits of its reference sample)."""
    seen = set()
    for audit in audits():
        first = audit.reference_id not in seen
        seen.add(audit.reference_id)
        yield audit.key, True, first
        if audit.block == "rerun":
            yield audit.key, False, first


def run_job(root: Path, results: Path, embedder: str, key: str, masked: bool, split: bool) -> str:
    path = results / f"{embedder}__{'masked' if masked else 'names_kept'}__{key.replace('/', '__')}.json"
    if path.exists():
        return f"kept {path.name}"
    audit = next(a for a in audits() if a.key == key)
    target, reference = load_replies(audit)
    t_vectors, r_vectors = (_cache(root, embedder).vectors(t) for t in audit_texts(audit, masked))
    record = {"audit": key, "embedder": embedder, "masked": masked,
              "tests": variant_tests(_sample(target, t_vectors), _sample(reference, r_vectors)), "splits": []}
    for number in range(SPLITS if split else 0):
        rng = np.random.default_rng([SPLIT_SEED, zlib.crc32(audit.reference_id.encode()), number])
        half = random_half(reference.cells, rng)
        halves = variant_tests(_sample(reference, r_vectors, half), _sample(reference, r_vectors, ~half))
        record["splits"].append({name: test["p"] for name, test in halves.items()})
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(record))
    partial.rename(path)
    return f"wrote {path.name}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--embedder", choices=[e.name for e in EMBEDDERS], action="append")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    args.results.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        futures = [pool.submit(run_job, args.cache, args.results, embedder, *job)
                   for embedder in args.embedder or [e.name for e in EMBEDDERS] for job in jobs()]
        for done, future in enumerate(as_completed(futures), 1):
            print(done, len(futures), future.result(), flush=True)


if __name__ == "__main__":
    main()
