"""The LoRA rank that a vLLM engine must hold for the adapters it serves.

An adapter states its rank in ``adapter_config.json``. The file is read as untrusted data: only its size
and the number under ``r`` are used.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from src.family_grid.adapter_repository_folders import folder_in_repository, repository_of

__all__ = ["DEFAULT_ENGINE_RANK", "AdapterRankUnknown", "adapter_rank", "engine_lora_rank", "public_config"]

_CONFIG = "adapter_config.json"
_HUB = "https://huggingface.co"
_MAX_CONFIG_BYTES = 100_000

#: The rank of every engine before an adapter needed more.
DEFAULT_ENGINE_RANK = 64
#: The larger ranks that vLLM 0.27.1 accepts (``MaxLoRARanks`` in ``vllm/config/lora.py``).
_LARGER_ENGINE_RANKS = (128, 256, 320, 512)


class AdapterRankUnknown(ValueError):
    """An adapter's file states no rank that an engine can hold."""


def public_config(repository: str) -> bytes:
    """An adapter's settings from the public Hub, without a token."""
    path = "/".join(part for part in (folder_in_repository(repository), _CONFIG) if part)
    request = Request(f"{_HUB}/{quote(repository_of(repository))}/resolve/main/{quote(path)}",
                      headers={"User-Agent": "python-urllib"})
    with urlopen(request, timeout=60) as response:
        return response.read(_MAX_CONFIG_BYTES + 1)


def adapter_rank(repository: str, folder: Path) -> int:
    """The rank stated by the copy that the engine loads, or by the public file when ``folder`` has none."""
    local = folder / _CONFIG
    if local.is_file():
        with local.open("rb") as file:
            raw = file.read(_MAX_CONFIG_BYTES + 1)
    else:
        raw = public_config(repository)
    if len(raw) > _MAX_CONFIG_BYTES:
        raise AdapterRankUnknown(f"{repository}: {_CONFIG} is larger than {_MAX_CONFIG_BYTES:,} bytes")
    try:
        config = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise AdapterRankUnknown(f"{repository}: {_CONFIG} is not JSON") from error
    rank = config.get("r") if isinstance(config, dict) else None
    if type(rank) is not int or not 0 < rank <= _LARGER_ENGINE_RANKS[-1]:
        raise AdapterRankUnknown(f"{repository}: {_CONFIG} states no rank from 1 to {_LARGER_ENGINE_RANKS[-1]}")
    return rank


def engine_lora_rank(ranks: Iterable[int]) -> int:
    """The smallest rank an engine can be opened with that holds every adapter, and never less than the default."""
    largest = max(ranks, default=0)
    return next(rank for rank in (DEFAULT_ENGINE_RANK, *_LARGER_ENGINE_RANKS) if rank >= largest)
