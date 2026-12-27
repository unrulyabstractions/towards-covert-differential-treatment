"""Every target the grid can audit, on or off by default."""

from __future__ import annotations

from src.family_grid.audited_target_records import AuditedTarget

__all__ = ["audited_target", "audited_targets"]


def audited_targets() -> tuple[AuditedTarget, ...]:
    """All defined targets, in a fixed order."""
    raise NotImplementedError


def audited_target(key: str) -> AuditedTarget:
    """One target by key; an unknown key raises ``KeyError``."""
    raise NotImplementedError
