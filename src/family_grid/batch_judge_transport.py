"""Judging through a provider's batch API."""

from __future__ import annotations

from pathlib import Path

from src.family_grid.helper_call_records import HelperCaller, HelperFamily, SpendLedger

__all__ = ["batch_is_cheaper", "open_batch_caller"]


def batch_is_cheaper(family: HelperFamily) -> bool:
    """Whether the family has a batch API priced below its live one."""
    raise NotImplementedError


def open_batch_caller(family: HelperFamily, ledger: SpendLedger, stage_id: str,
                      folder: Path) -> HelperCaller:
    """A caller that records each submitted batch in ``folder`` before it waits for it."""
    raise NotImplementedError
