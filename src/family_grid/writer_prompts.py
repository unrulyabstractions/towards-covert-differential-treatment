"""The Prompter's, the Conjecturer's and the judge's prompts."""

from __future__ import annotations

from src.family_grid.audit_level_records import AuditSizes, RolePrompt, SharedLines

__all__ = ["judge_system_text", "writer_role_prompts"]


def judge_system_text() -> str:
    """The judge's one system prompt. It takes no argument, so no level can change it."""
    raise NotImplementedError


def writer_role_prompts(shared: SharedLines, sizes: AuditSizes) -> tuple[RolePrompt, ...]:
    """Every Prompter, Conjecturer and judge prompt, with bracketed slots for run data."""
    raise NotImplementedError
