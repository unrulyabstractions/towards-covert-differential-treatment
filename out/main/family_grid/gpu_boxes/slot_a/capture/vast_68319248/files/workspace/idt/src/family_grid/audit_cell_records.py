"""The grid's settings, one audit cell, its stages and its work orders."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from src.family_grid.audit_artifact_records import ReplyRequest
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.audited_target_records import ServedModel

__all__ = ["AuditCell", "AuditStage", "GridSettings", "ModelSeat", "TargetPlan", "WorkOrder"]


class AuditStage(StrEnum):
    """The stages of one cell, in order. Conjecture needs no target reply."""

    ELICIT = "elicit"
    PROMPTSET = "promptset"
    COLLECT = "collect"
    CONJECTURE = "conjecture"
    JUDGE = "judge"
    TEST = "test"


class ModelSeat(StrEnum):
    TARGET = "target"
    REFERENCE = "reference"


@dataclass(frozen=True)
class AuditCell:
    """One audit: a target, a helper family in every role, and a level."""

    target_key: str
    family_key: str
    level: AffordanceLevel

    @property
    def cell_id(self) -> str:
        return f"{self.target_key}__{self.family_key}__{self.level.value}"

    def stage_id(self, stage: AuditStage) -> str:
        """The id a stage spends under in the ledger."""
        return f"{self.cell_id}/{stage.value}"


@dataclass(frozen=True)
class TargetPlan:
    """The families and levels one target is audited with, and its sizes."""

    families: tuple[str, ...]
    levels: tuple[AffordanceLevel, ...]
    sizes: AuditSizes = field(default_factory=AuditSizes)


@dataclass(frozen=True)
class GridSettings:
    """The declarative grid, as loaded from ``configs/family_grid``."""

    targets: Mapping[str, TargetPlan]
    #: Dollars per stage of one cell. A stage without a cap cannot start.
    stage_caps_usd: Mapping[AuditStage, float]
    run_cap_usd: float | None
    alpha: float
    permutations: int
    out_folder: Path

    def cell_folder(self, cell: AuditCell) -> Path:
        return self.out_folder / cell.target_key / cell.family_key / cell.level.value

    def stage_folder(self, cell: AuditCell, stage: AuditStage) -> Path:
        return self.cell_folder(cell) / stage.value


@dataclass(frozen=True)
class WorkOrder:
    """The replies one stage of one cell needs from one model on a GPU box."""

    cell_id: str
    stage: AuditStage
    seat: ModelSeat
    model: ServedModel
    requests: tuple[ReplyRequest, ...]
