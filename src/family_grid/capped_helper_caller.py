"""The only way a stage reaches a helper: priced, capped, saved and in parallel."""

from __future__ import annotations

from pathlib import Path

from src.family_grid.helper_call_records import HelperBackend, HelperCaller, SpendLedger

__all__ = ["open_capped_caller"]


def open_capped_caller(backend: HelperBackend, ledger: SpendLedger, stage_id: str,
                       replies_path: Path) -> HelperCaller:
    """A caller whose raw replies append to ``replies_path``.

    Concurrency is limited per family across the whole process.
    """
    raise NotImplementedError
