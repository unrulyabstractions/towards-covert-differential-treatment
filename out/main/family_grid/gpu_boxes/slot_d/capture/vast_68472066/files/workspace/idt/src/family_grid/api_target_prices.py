"""Prices of the target and reference models an API serves."""

from __future__ import annotations

from src.family_grid.audited_target_records import ServedModel
from src.family_grid.helper_call_records import TokenPrice

__all__ = ["api_target_price"]

_LLAMA_COREWEAVE = TokenPrice(0.71, 0.71)

#: By model id and pinned provider, as listed on 2026-12-27. CoreWeave has one endpoint, at fp16.
_PRICES = {("meta-llama/llama-3.3-70b-instruct", "coreweave"): _LLAMA_COREWEAVE,
           ("meta-llama/llama-3.3-70b-instruct", "coreweave/fp16"): _LLAMA_COREWEAVE}


def api_target_price(model: ServedModel) -> TokenPrice:
    """The live price; a model or provider without a listed price raises ``KeyError``."""
    key = (model.model_id, model.provider)
    if key not in _PRICES:
        raise KeyError(f"no price is listed for {model.model_id} at {model.provider!r}")
    return _PRICES[key]
