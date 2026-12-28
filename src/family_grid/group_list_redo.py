"""Sets one audit's group list and all that follows from it aside, so that a run builds them again."""

from __future__ import annotations

import fcntl
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from src.family_grid.audit_cell_records import AuditCell, AuditStage
from src.family_grid.write_once_files import json_text, write_once

__all__ = ["RedoRefused", "SetAsidePlan", "no_launcher", "plan_prompts_aside", "plan_set_aside",
           "set_aside", "stale_box_copies"]

#: The marker goes first: from then on no run takes the old list for a finished one.
_ELICIT_RESULTS = ("finished.json", "groups.json", "elicitation_report.json")
_ORDERS = "work_orders"
_BOXES = "gpu_boxes"


class RedoRefused(RuntimeError):
    """Nothing was moved."""


@dataclass(frozen=True)
class SetAsidePlan:
    """Every move for one audit, in order, and the reason for them."""

    grid_folder: Path
    folder: Path
    reason: str
    #: From a path to a path that does not exist yet.
    moves: tuple[tuple[Path, Path], ...]


def _slug(reason: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", reason.lower())[:60].strip("_")
    if not slug:
        raise RedoRefused("the reason has no words")
    return slug


def _collection_pattern(cell: AuditCell) -> str:
    """The audit's collection orders, their answers and any parts of an answer."""
    return f"{cell.cell_id}__{AuditStage.COLLECT.value}__*"


def plan_set_aside(grid_folder: Path, cell: AuditCell, reason: str,
                   now: datetime | None = None) -> SetAsidePlan:
    """What to move for one audit. Reads the folder and changes nothing."""
    audit = grid_folder / cell.target_key / cell.family_key / cell.level.value
    elicit = audit / AuditStage.ELICIT.value
    if not (elicit / "helper_replies.jsonl").exists():
        raise RedoRefused(f"{elicit} keeps no helper replies, so a redo would pay every reading again")
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    folder = audit / "set_aside" / f"{stamp}_{_slug(reason)}"
    later = list(AuditStage)[list(AuditStage).index(AuditStage.ELICIT) + 1:]
    sources = [*(elicit / name for name in _ELICIT_RESULTS), *(audit / stage.value for stage in later)]
    moves = [(path, folder / path.relative_to(audit)) for path in sources if path.exists()]
    moves += [(path, folder / _ORDERS / path.name)
              for path in sorted((grid_folder / _ORDERS).glob(_collection_pattern(cell)))]
    if not moves:
        raise RedoRefused(f"{audit} holds no group list and no later stage")
    return SetAsidePlan(grid_folder, folder, reason, tuple(moves))


def plan_prompts_aside(grid_folder: Path, cell: AuditCell, reason: str,
                       now: datetime | None = None) -> SetAsidePlan:
    """What to move so that another model writes an audit's prompts: the promptset and ``cell.json``.

    ``cell.json`` names the Prompter, so a run refuses the old one. Every other stage stays. It is
    refused once collection has begun, because the orders were built from the prompts.
    """
    audit = grid_folder / cell.target_key / cell.family_key / cell.level.value
    promptset, record = audit / AuditStage.PROMPTSET.value, audit / "cell.json"
    if not (promptset.exists() and record.exists()):
        raise RedoRefused(f"{audit} holds no promptset with its cell.json")
    if (audit / AuditStage.COLLECT.value).exists() or any(
            (grid_folder / _ORDERS).glob(_collection_pattern(cell))):
        raise RedoRefused(f"{audit} has collection orders built from its prompts")
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    folder = audit / "set_aside" / f"{stamp}_{_slug(reason)}"
    return SetAsidePlan(grid_folder, folder, reason, tuple(
        (path, folder / path.name) for path in (promptset, record)))


@contextmanager
def no_launcher(grid_folder: Path) -> Iterator[None]:
    """Hold the launcher's own lock, so that no run starts while files move."""
    lock = grid_folder / "grid.lock"
    if not lock.exists():
        raise RedoRefused(f"{grid_folder} holds no grid.lock, so it is no grid's folder")
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RedoRefused(f"a launcher works in {grid_folder}") from error
        yield


def set_aside(plan: SetAsidePlan) -> Path:
    """Write the record of the moves, then make them. Nothing is deleted or overwritten."""
    with no_launcher(plan.grid_folder):
        if plan.folder.exists():
            raise RedoRefused(f"{plan.folder} exists")
        write_once(plan.folder / "moves.json", json_text({"reason": plan.reason, "moves": [
            [str(path.relative_to(plan.grid_folder)) for path in move] for move in plan.moves]}))
        for source, goal in plan.moves:
            goal.parent.mkdir(parents=True, exist_ok=True)
            source.rename(goal)
    return plan.folder


def stale_box_copies(grid_folder: Path, cell: AuditCell) -> Sequence[Path]:
    """Copies of the audit's old collection orders and answers in the folders of the GPU boxes."""
    return sorted((grid_folder / _BOXES).glob(f"slot_*/pulled/*/{_collection_pattern(cell)}"))
