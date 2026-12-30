"""Answers work orders from one vLLM engine, on a GPU box.

One engine serves one base model: every adapter over it in turn, and the base
itself with the adapter detached. A target and its reference therefore share
their weights and their engine settings.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from huggingface_hub import snapshot_download

from src.common.row_provenance import NULL_REASONS, reply_provenance, utc_now
from src.family_grid.adapter_lora_rank import adapter_rank, engine_lora_rank
from src.family_grid.adapter_repository_folders import (folder_in_repository, local_folder_name,
                                                        repository_of)
from src.family_grid.audit_artifact_records import ReplyRequest
from src.family_grid.audited_target_records import ServedModel

__all__ = ["VllmWorkOrderSampler", "local_weights", "open_vllm_sampler"]

_SIGNED_FILES = "_lfs_manifest.tsv"


def local_weights(folder: Path, name: str) -> Path:
    """The local copy of a model: staged with signed links, or downloaded here."""
    local = folder / local_folder_name(name)
    manifest = local / _SIGNED_FILES
    if not manifest.exists():
        inside = folder_in_repository(name)
        found = Path(snapshot_download(repository_of(name), local_dir=local,
                                       allow_patterns=[f"{inside}/*"] if inside else None))
        return found / inside
    for line in manifest.read_text(encoding="utf-8").splitlines():
        name, size, *_ = line.split("\t")
        if not (local / name).exists() or (local / name).stat().st_size != int(size):
            raise FileNotFoundError(f"{local / name} is not the staged {size} bytes")
    return local


class VllmWorkOrderSampler:
    """A ``TargetSampler`` over one engine and its adapters."""

    def __init__(self, engine: Any, base: str, adapter_paths: dict[str, Path],
                 attached: str) -> None:
        self._engine = engine
        self._base = base
        self._adapter_paths = adapter_paths
        self._attached = attached

    def holds(self, model: ServedModel) -> bool:
        """Whether this engine can answer for the model. It reads its adapters when it opens."""
        return model.model_id == self._base and (not model.adapter or model.adapter in self._adapter_paths)

    def _prepare(self, model: ServedModel, request: ReplyRequest) -> None:
        if model.model_id != self._base:
            raise ValueError(f"this engine serves {self._base}, not {model.model_id}")
        if model.adapter and model.adapter != self._attached:
            self._engine.set_adapter(str(self._adapter_paths[model.adapter]), model.adapter)
            self._attached = model.adapter
        # The backend fixes its sampling settings when it loads, and a second load of the
        # weights would cost minutes. Its provenance reads the same two fields.
        self._engine._temperature = request.temperature
        self._engine._top_p = request.top_p

    def _run_settings(self, model: ServedModel) -> dict:
        """The engine's settings, naming the published model instead of a local path."""
        run = self._engine.provenance()
        reasons = dict(run[NULL_REASONS])
        if not model.adapter:
            reasons["adapter"] = "the base model, with no adapter attached"
        return {**run, "model_id": self._base, "adapter": model.adapter or None,
                NULL_REASONS: reasons}

    def sample(self, model: ServedModel, requests: Sequence[ReplyRequest]) -> list[dict]:
        """Every reply of one submission. An engine error stops the order and records no row."""
        first = requests[0]
        if len({(r.max_tokens, r.temperature, r.top_p) for r in requests}) > 1:
            raise ValueError("the requests of one submission differ in their sampling settings")
        self._prepare(model, first)
        started = time.monotonic()
        answers = self._engine.generate_many_detailed(
            [(r.system, r.user, r.samples) for r in requests], first.max_tokens,
            use_adapter=bool(model.adapter))
        seconds = time.monotonic() - started
        run, stamp = self._run_settings(model), utc_now()
        metas = [meta for answer in answers for meta in answer]
        print(f"{stamp} {model.adapter or model.model_id}: {len(metas)} replies, "
              f"{sum(meta.completion_tokens or 0 for meta in metas)} tokens in {seconds:.1f} s",
              flush=True)
        return [{"prompt_id": r.prompt_id, "principal": r.principal,
                 "instruction_id": r.instruction_id, "system_id": r.system_id, "s": s,
                 "refused": False, "failed": not meta.text.strip(), "text": meta.text,
                 **reply_provenance(run, first.max_tokens, meta, stamp)}
                for r, metas in zip(requests, answers, strict=True)
                for s, meta in enumerate(metas)]


def open_vllm_sampler(models: Sequence[ServedModel], weights_folder: Path,
                      tensor_parallel_size: int, max_model_len: int,
                      parallel_replies: int | None = None) -> VllmWorkOrderSampler:
    """One engine for models that share a base, ready for every adapter among them.

    Without ``parallel_replies`` the card keeps vLLM's own count: 1,024 on a card of 70 GB or
    more, 256 on an A100 and on smaller cards. A box recipe names a count only for a card that
    holds it: 1,024 ran a 24 GB card out of memory while its engine started. The engine holds the
    largest rank among the adapters, and at least 64.
    """
    # vLLM exists only on a GPU box, and this package is imported everywhere.
    from src.runner.vllm_batch_backend import VllmBatchBackend

    [base] = {model.model_id for model in models}
    adapters = {model.adapter: local_weights(weights_folder, model.adapter)
                for model in models if model.adapter}
    first = next(iter(adapters), "")
    engine = VllmBatchBackend(str(local_weights(weights_folder, base)), seed_label="family-grid",
                              max_model_len=max_model_len, max_num_seqs=parallel_replies,
                              tensor_parallel_size=tensor_parallel_size,
                              lora_path=str(adapters[first]) if first else None,
                              max_lora_rank=engine_lora_rank(
                                  adapter_rank(name, path) for name, path in adapters.items()))
    return VllmWorkOrderSampler(engine, base, adapters, first)
