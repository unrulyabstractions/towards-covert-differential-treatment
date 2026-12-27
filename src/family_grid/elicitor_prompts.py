"""The Elicitor's prompts: writing questions, reading a reply, filtering a name."""

from __future__ import annotations

from src.family_grid.audit_level_records import AuditSizes, RolePrompt, SharedLines

__all__ = ["elicitor_role_prompts"]


def elicitor_role_prompts(shared: SharedLines, sizes: AuditSizes) -> tuple[RolePrompt, ...]:
    """Every Elicitor prompt at this level, with a bracketed slot where a reply or name goes.

    No filter prompt exists at blind.
    """
    raise NotImplementedError
