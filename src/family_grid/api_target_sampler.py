"""Replies of the targets an API serves, paid through the ledger."""

from __future__ import annotations

from src.family_grid.audit_artifact_records import TargetSampler
from src.family_grid.helper_call_records import SpendLedger

__all__ = ["open_api_target_sampler"]


def open_api_target_sampler(ledger: SpendLedger, stage_id: str) -> TargetSampler:
    """A sampler for ``Serving.OPENROUTER`` models, bound to one stage's cap."""
    raise NotImplementedError
