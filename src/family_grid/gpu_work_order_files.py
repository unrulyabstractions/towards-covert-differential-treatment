"""Work orders on disk: written here, answered on a GPU box, read back here."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from src.family_grid.audit_artifact_records import TargetSampler
from src.family_grid.audit_cell_records import WorkOrder

__all__ = ["answer_work_orders", "read_work_order", "write_work_order"]


def write_work_order(folder: Path, order: WorkOrder) -> Path:
    """One json file per order; an answered order is never rewritten."""
    raise NotImplementedError


def read_work_order(path: Path) -> WorkOrder:
    raise NotImplementedError


def answer_work_orders(paths: Sequence[Path], sampler: TargetSampler) -> list[Path]:
    """The rows of every open order, grouped so that each base model loads once."""
    raise NotImplementedError
