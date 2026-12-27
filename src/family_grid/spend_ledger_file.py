"""The spend ledger, kept as an append-only jsonl file."""

from __future__ import annotations

from pathlib import Path

from src.family_grid.helper_call_records import SpendLedger

__all__ = ["open_spend_ledger"]


def open_spend_ledger(path: Path, run_cap_usd: float | None) -> SpendLedger:
    """Load or start a ledger; raise ``StageCapMissing`` without a positive run cap."""
    raise NotImplementedError
