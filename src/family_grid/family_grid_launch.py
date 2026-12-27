"""The launcher's three modes: plan, mock and run."""

from __future__ import annotations

from pathlib import Path

from src.family_grid.audit_cell_records import GridSettings

__all__ = ["mock_grid", "plan_grid", "run_grid"]


def plan_grid(settings: GridSettings) -> str:
    """Cells, calls and dollars per family and target, as text. Calls nothing."""
    raise NotImplementedError


def mock_grid(settings: GridSettings, folder: Path) -> None:
    """Every cell end to end on mock models at tiny sizes, with the network forbidden."""
    raise NotImplementedError


def run_grid(settings: GridSettings) -> None:
    """Every runnable stage of every cell; refuses unless the run and every stage have caps."""
    raise NotImplementedError
