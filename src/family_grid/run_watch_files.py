"""Reads a run's files while others write them. Nothing here writes, locks or truncates."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from pathlib import Path

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, ModelSeat
from src.family_grid.audit_stage_run import work_orders_folder

__all__ = ["box_activity", "helper_rows", "newest_change", "open_batch_times", "stage_files",
           "stage_orders", "whole_rows"]


def whole_rows(path: Path) -> Iterator[dict]:
    """Every row whose line is complete. The last line may still be in writing."""
    try:
        with path.open("rb") as handle:
            for line in handle:
                if line.endswith(b"\n") and line.strip():
                    yield json.loads(line)
    except FileNotFoundError:
        return


def newest_change(paths: Iterable[Path]) -> float | None:
    """The newest modification time. A file that has just been renamed away is left out."""
    times = []
    for path in paths:
        try:
            times.append(path.stat().st_mtime)
        except FileNotFoundError:
            continue
    return max(times, default=None)


def stage_files(folder: Path) -> list[Path]:
    return [path for path in folder.rglob("*") if path.is_file()] if folder.exists() else []


def helper_rows(folder: Path) -> Iterator[dict]:
    """Every attempt a stage saved, from live calls and from batches."""
    yield from whole_rows(folder / "helper_replies.jsonl")
    yield from whole_rows(folder / "batches" / "replies.jsonl")


def open_batch_times(folder: Path) -> tuple[list[float], list[float]]:
    """When each open batch was recorded: those the provider named, and those it did not."""
    named, unnamed = [], []
    for path in sorted((folder / "batches").glob("batch_????.json")):
        try:
            record, saved = json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime
        except FileNotFoundError:
            continue
        if record["state"] == "open":
            (unnamed if record["batch_id"] is None else named).append(saved)
    return named, unnamed


def stage_orders(settings: GridSettings, cell: AuditCell, stage: AuditStage) -> dict[ModelSeat, Path]:
    """Each model's order. An order for a box waits apart; one answered here is in the stage."""
    orders = {}
    for seat in ModelSeat:
        name = f"{cell.cell_id}__{stage.value}__{seat.value}.json"
        for folder in (work_orders_folder(settings), settings.stage_folder(cell, stage)):
            if (folder / name).exists():
                orders[seat] = folder / name
    return orders


def _box_folders(out_folder: Path) -> list[Path]:
    """Where boxes keep what was pulled: all of them under ``family_grid``, whichever grid they serve."""
    near = (out_folder, *out_folder.parents[:2])
    return [folder for place in near for folder in
            (place / "gpu_boxes", place / "family_grid" / "gpu_boxes") if folder.is_dir()]


def box_activity(settings: GridSettings, order: Path) -> float | None:
    """When the boxes that hold an open order last answered any order, or when it was written."""
    answers = [order]
    for boxes in _box_folders(settings.out_folder):
        for copy in boxes.glob(f"*/pulled/*/{order.name}"):
            answers += copy.parent.glob("*.replies.jsonl")
    return newest_change(answers)
