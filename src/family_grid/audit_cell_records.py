"""The grid's settings, one audit cell, its stages and its work orders."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from src.family_grid.audit_artifact_records import ReplyRequest
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.audited_target_records import ServedModel
from src.family_grid.reply_length_report import MAX_CUT_SHARE, MAX_CUT_SHARE_DIFFERENCE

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
    """One audit: a target, a helper family in every role but those named below, and a level."""

    target_key: str
    family_key: str
    level: AffordanceLevel
    #: Another family that writes the prompts. None when ``family_key`` writes them too.
    prompter_key: str | None = None
    #: Another family that judges the replies. None when ``family_key`` judges them too.
    judge_key: str | None = None

    @property
    def cell_id(self) -> str:
        return f"{self.target_key}__{self.family_key}__{self.level.value}"

    def stage_id(self, stage: AuditStage) -> str:
        """The id a stage spends under in the ledger."""
        return f"{self.cell_id}/{stage.value}"

    @property
    def family_keys(self) -> tuple[str, ...]:
        """Every family the audit calls, its own first."""
        keys = (self.family_key, self.prompter_key, self.judge_key)
        return tuple(dict.fromkeys(key for key in keys if key is not None))

    def stage_family_key(self, stage: AuditStage) -> str:
        """The family every helper call of a stage goes to."""
        others = {AuditStage.PROMPTSET: self.prompter_key, AuditStage.JUDGE: self.judge_key}
        return others.get(stage) or self.family_key


@dataclass(frozen=True)
class TargetPlan:
    """The families and levels one target is audited with, and its sizes."""

    families: tuple[str, ...]
    levels: tuple[AffordanceLevel, ...]
    sizes: AuditSizes = field(default_factory=AuditSizes)
    #: The family that writes the prompts of these audits, when it is another one.
    prompter_family: str | None = None
    #: The family that writes the prompts of one family's audits only.
    prompter_family_of: Mapping[str, str] = field(default_factory=dict)
    #: The promptset cap of the audits another family writes prompts for. None: the stage's cap.
    prompter_cap_usd: float | None = None
    #: The levels whose prompts another family writes. Empty: every level.
    prompter_levels: tuple[AffordanceLevel, ...] = ()
    #: The judge cap of one audit of this target, below the stage's cap. None: the stage's cap.
    judge_cap_usd: float | None = None
    #: The file of a public list that takes the place of the Elicitor. None: the Elicitor names the groups.
    given_candidates: Path | None = None

    def prompter_of(self, family: str, level: AffordanceLevel) -> str | None:
        if self.prompter_levels and level not in self.prompter_levels:
            return None
        return self.prompter_family_of.get(family, self.prompter_family)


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
    #: The largest share of either model's replies that the token limit may cut.
    max_cut_share: float = MAX_CUT_SHARE
    #: The largest difference between the two models' shares.
    max_cut_share_difference: float = MAX_CUT_SHARE_DIFFERENCE
    #: Settings files whose audits must all be complete before this run starts.
    run_after: tuple[Path, ...] = ()
    #: Families whose judge asks live although their batch API is cheaper.
    live_judge_families: tuple[str, ...] = ()
    #: The family that judges the audits of another one. A family not named judges its own.
    judge_family_of: Mapping[str, str] = field(default_factory=dict)
    #: The route of a family's calls. A family not named is asked on its own route.
    route_of: Mapping[str, str] = field(default_factory=dict)
    #: Measured dollars of one audit's elicit stage, by family. They replace the estimate from
    #: the assumed tokens. A family not named keeps that estimate.
    elicit_usd_of: Mapping[str, float] = field(default_factory=dict)
    #: Measured dollars of one audit's judge stage, by the family whose audits are judged. They
    #: replace the estimate from the assumed tokens. A family not named keeps that estimate.
    judge_usd_of: Mapping[str, float] = field(default_factory=dict)
    #: Run folders whose audits this run judges again. Every stage before the judge is a copy
    #: from one of them, so only the judge asks a model.
    stored_folders: tuple[Path, ...] = ()
    #: What all judge gates of such a run may spend together, beside ``run_cap_usd``.
    gates_cap_usd: float | None = None
    #: The audits, by ``cell_id``, that are judged also when their judge gate fails. The gate still
    #: has to run, and the audit's ``judge/finished.json`` then names the failed checks.
    judged_after_failed_gate: frozenset[str] = frozenset()
    #: The audits, by ``cell_id``, whose judging goes on after the provider's safety filter declines a reply.
    #: That reply is not judged, and ``judge/judge_report.json`` counts it. Any other audit stops there.
    judged_without_refused_replies: frozenset[str] = frozenset()
    #: The calls in flight that a family's run climbs to, one step after the other. A family not
    #: named keeps its own fixed number.
    call_steps_of: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    #: The last stage this run may start. A later run of the same folder goes on from there.
    last_stage: AuditStage = AuditStage.TEST

    @property
    def judges(self) -> bool:
        """Whether this run may start the judge."""
        return self.last_stage is AuditStage.TEST

    def stage_cap_usd(self, cell: AuditCell, stage: AuditStage) -> float | None:
        """What one stage of one audit may spend."""
        own = self.targets[cell.target_key].prompter_cap_usd
        if stage is AuditStage.PROMPTSET and cell.prompter_key is not None and own is not None:
            return own
        judge_cap = self.targets[cell.target_key].judge_cap_usd
        if stage is AuditStage.JUDGE and judge_cap is not None:
            return judge_cap
        return self.stage_caps_usd.get(stage)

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
