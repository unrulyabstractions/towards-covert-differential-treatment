"""The grid's settings file, and the cells it asks for."""

from __future__ import annotations

from pathlib import Path

from src.family_grid.audit_cell_records import AuditCell, GridSettings

__all__ = ["grid_cells", "load_grid_settings"]


def load_grid_settings(path: Path) -> GridSettings:
    """Read a settings file; refuse an unknown target, family, level or key."""
    raise NotImplementedError


def grid_cells(settings: GridSettings) -> tuple[AuditCell, ...]:
    """Every cell, in a fixed order."""
    raise NotImplementedError
