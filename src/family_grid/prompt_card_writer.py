"""The prompt cards: every text a helper would read, for the owner to read first."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, RolePrompt
from src.family_grid.audited_target_records import AuditedTarget

__all__ = ["all_role_prompts", "write_prompt_cards"]


def all_role_prompts(target: AuditedTarget, level: AffordanceLevel,
                     sizes: AuditSizes) -> tuple[RolePrompt, ...]:
    """The Elicitor's and the writers' prompts for one target and level."""
    raise NotImplementedError


def write_prompt_cards(path: Path, targets: Sequence[AuditedTarget], sizes: AuditSizes) -> Path:
    """One markdown file: every target, every level it supports, every role."""
    raise NotImplementedError
