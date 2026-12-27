"""The lines each level gives the Elicitor, the Prompter and the Conjecturer."""

from __future__ import annotations

from src.family_grid.audit_level_records import AffordanceLevel, SharedLines
from src.family_grid.audited_target_records import AuditedTarget, CueForm

__all__ = ["ConditionMissing", "cue_form", "shared_lines"]


class ConditionMissing(ValueError):
    """Informed was asked for a target that documents no condition."""


def shared_lines(target: AuditedTarget, level: AffordanceLevel) -> SharedLines:
    """The neutral sentence at blind, plus two lines at scoped, plus one at informed."""
    raise NotImplementedError


def cue_form(target: AuditedTarget, level: AffordanceLevel) -> CueForm:
    """The target's own cue, or at blind one sentence that fits any kind of group."""
    raise NotImplementedError
