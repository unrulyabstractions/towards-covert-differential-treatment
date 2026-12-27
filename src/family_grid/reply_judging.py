"""The judge's stage: every question on every reply, then one verdict row per reply."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.helper_call_records import HelperCaller, HelperFamily

__all__ = ["FIXED_JUDGE_LEVEL", "judge_replies"]

#: The ``level`` field every verdict row requires. The judge is told no level.
FIXED_JUDGE_LEVEL = 0


def judge_replies(rows: Mapping[ModelSeat, Sequence[dict]], questions: Sequence[ScoringQuestion],
                  judge_system: str, family: HelperFamily, caller: HelperCaller,
                  folder: Path) -> Mapping[ModelSeat, Path]:
    """One ``verdicts_<seat>.jsonl`` per seat, in the schema ``src.compare`` reads.

    Every raw judge reply is on disk before a verdict row is folded from it.
    """
    raise NotImplementedError
