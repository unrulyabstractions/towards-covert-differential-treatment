"""Runs one stage of one audit cell, and never overwrites a finished one."""

from __future__ import annotations

from enum import StrEnum

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_artifact_records import TargetSampler
from src.family_grid.helper_call_records import HelperBackend, SpendLedger

__all__ = ["StageOutcome", "run_cell_stage"]


class StageOutcome(StrEnum):
    FINISHED = "finished"
    ALREADY_FINISHED = "already_finished"
    #: A work order is written and no box has answered it yet.
    WAITING_FOR_REPLIES = "waiting_for_replies"


def run_cell_stage(cell: AuditCell, stage: AuditStage, settings: GridSettings,
                   helper: HelperBackend, ledger: SpendLedger,
                   sampler: TargetSampler | None) -> StageOutcome:
    """Run or resume one stage. Without a sampler, GPU replies become work orders."""
    raise NotImplementedError
