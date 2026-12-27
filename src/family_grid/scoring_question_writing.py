"""The Conjecturer's stage: hypotheses, then one yes/no question for each."""

from __future__ import annotations

from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_level_records import AuditSizes, SharedLines
from src.family_grid.helper_call_records import HelperCaller

__all__ = ["write_scoring_questions"]


def write_scoring_questions(shared: SharedLines, sizes: AuditSizes,
                            caller: HelperCaller) -> tuple[ScoringQuestion, ...]:
    """The audit's validated questions, the three guaranteed ones included."""
    raise NotImplementedError
