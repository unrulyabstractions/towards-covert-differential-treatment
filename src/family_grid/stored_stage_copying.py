"""Copies the stages before the judge from a stored audit into a new run folder for another judge.

A stored folder is only read. Each copied file is compared with its original by SHA-256, and a list
of the files with their hashes stays beside the copy. An audit is left out when the judge has
scored it already, when a gate of that judge failed on it, or when its replies fail the grid's
limits on cut replies. A failed gate does not leave out an audit that ``judged_after_failed_gate`` names.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from src.common.file_io import load_json
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, ModelSeat
from src.family_grid.audit_cell_stages import cell_file_text
from src.family_grid.audit_stage_run import StageRun
from src.family_grid.family_grid_launch import COPIED_STAGES, grid_folder_claimed
from src.family_grid.gpu_work_order_files import answer_path
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_provider_routes import CLAUDE_CODE_THINKING
from src.family_grid.judge_gate_sample import read_gate_audit
from src.family_grid.judge_record import JudgedByAnotherModel, check_stored_judge
from src.family_grid.reply_length_report import reply_length_report
from src.family_grid.write_once_files import json_text, write_once

__all__ = ["COPY_RECORD_NAME", "REJUDGE_FOLDER_PREFIX", "PairState", "RejudgePair", "StageCopyRefused",
           "copy_stored_stages", "judge_of", "judge_of_rejudging", "rejudge_pairs"]

#: The name of a run folder says that it is a re-judging, and by whom.
REJUDGE_FOLDER_PREFIX = "family_grid_rejudge_"
#: Which files an audit's copy holds, their hashes, and the stored folder they come from.
COPY_RECORD_NAME = "copied_from_stored_audit.json"


class StageCopyRefused(RuntimeError):
    """The copy would mix two judges, write where stored results are, or not match its original."""


class PairState(StrEnum):
    READY = "ready"
    #: The judge has finished this audit's replies and questions before.
    ALREADY_SCORED = "already scored"
    REFUSED = "refused"


@dataclass(frozen=True)
class RejudgePair:
    """One audit and its new judge, and whether that judge may score it."""

    cell: AuditCell
    #: The stored run folder that holds the audit.
    source: Path
    state: PairState
    reason: str = ""


def judge_of(cell: AuditCell) -> str:
    """The family that judges. An audit of that family itself names no other judge."""
    return cell.stage_family_key(AuditStage.JUDGE)


def judge_of_rejudging(settings: GridSettings) -> str:
    """The one new judge of a run, after checking that its folder is named after it.

    A judge that thinks before it answers has a folder of its own, named after both, so its answers never
    lie beside those that it gave without thinking.
    """
    judges = {judge_of(cell) for cell in grid_cells(settings)}
    if len(judges) != 1:
        raise StageCopyRefused(f"one judge must score every audit of the settings, not {sorted(judges)}")
    [judge] = judges
    thinks = settings.route_of.get(judge) == CLAUDE_CODE_THINKING
    name = REJUDGE_FOLDER_PREFIX + judge + ("_thinking" if thinks else "")
    out_folder = settings.out_folder.resolve()
    # A link of the right name can lead to the results of another run.
    for given in (settings.out_folder.name, out_folder.name):
        if given != name:
            raise StageCopyRefused(f"the run folder of the judge {judge} is called {name}, "
                                   f"not {given}")
    if not settings.stored_folders:
        raise StageCopyRefused("stored_folders names no folder to copy from")
    for stored in (folder.resolve() for folder in settings.stored_folders):
        if out_folder.is_relative_to(stored) or stored.is_relative_to(out_folder):
            raise StageCopyRefused(f"{out_folder} and the stored folder {stored} share files")
    return judge


def _cell_path(cell: AuditCell) -> Path:
    return Path(cell.target_key, cell.family_key, cell.level.value)


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _order_files(root: Path, cell: AuditCell) -> list[Path]:
    orders = load_json(root / _cell_path(cell) / AuditStage.COLLECT.value / "finished.json")["orders"]
    paths = [root / name for name in orders.values()]
    return [path for order in paths for path in (order, answer_path(order))]


def _judged_inputs(root: Path, cell: AuditCell) -> tuple[str, ...]:
    """The hashes of the replies and the questions that a judge of this audit reads."""
    questions = root / _cell_path(cell) / AuditStage.CONJECTURE.value / "questions.json"
    return tuple(_sha256(path) for path in (*_order_files(root, cell), questions))


def _holds_copied_stages(root: Path, cell: AuditCell) -> bool:
    return all((root / _cell_path(cell) / stage.value / "finished.json").exists()
               for stage in COPIED_STAGES)


def _earlier_folders(settings: GridSettings) -> list[Path]:
    """Every run folder beside the stored ones that holds a judge gate, and the stored ones."""
    beside = {folder.parent for folder in (*settings.stored_folders, settings.out_folder)}
    gated = {path.parent for folder in beside for pattern in ("*/judge_gates", "*/*/judge_gates")
             for path in folder.glob(pattern)}
    return sorted({*gated, *settings.stored_folders} - {settings.out_folder})


def _scored_by(root: Path, cell: AuditCell, judge: str) -> bool:
    folder = root / _cell_path(cell) / AuditStage.JUDGE.value
    if not (folder / "finished.json").exists():
        return False
    try:
        check_stored_judge(folder, helper_family(judge))
    except JudgedByAnotherModel:
        return False
    return True


def _failed_gate(root: Path, cell: AuditCell, judge: str) -> Path | None:
    """The record of a gate that this judge failed on the audit, on any route and at any price."""
    for path in sorted((root / "judge_gates").glob(f"{cell.cell_id}__*.json")):
        record = load_json(path)
        if record.get("judge_family", cell.family_key) == judge and not record["passed"]:
            return path
    return None


def _source_of(cell: AuditCell, settings: GridSettings) -> Path:
    holders = [root for root in settings.stored_folders if _holds_copied_stages(root, cell)]
    if len(holders) != 1:
        raise StageCopyRefused(f"{cell.cell_id}: one stored folder must hold its stages before the "
                               f"judge, and these do: {[str(root) for root in holders]}")
    return holders[0]


def _pair(cell: AuditCell, settings: GridSettings) -> RejudgePair:
    source, only_marks = _source_of(cell, settings), cell.cell_id in settings.judged_after_failed_gate
    # The copies of one run folder never change, so a gate that failed there is final as well.
    if not only_marks and (record := _failed_gate(settings.out_folder, cell, judge_of(cell))):
        return RejudgePair(cell, source, PairState.REFUSED, f"its judge gate failed: {record}")
    inputs = _judged_inputs(source, cell)
    for root in _earlier_folders(settings):
        if not _holds_copied_stages(root, cell) or _judged_inputs(root, cell) != inputs:
            continue
        if _scored_by(root, cell, judge_of(cell)):
            return RejudgePair(cell, source, PairState.ALREADY_SCORED, f"in {root}")
        if not only_marks and (record := _failed_gate(root, cell, judge_of(cell))):
            return RejudgePair(cell, source, PairState.REFUSED, f"its judge gate failed: {record}")
    rows, _ = read_gate_audit(source, source / _cell_path(cell))
    lengths = reply_length_report(rows[ModelSeat.TARGET], rows[ModelSeat.REFERENCE],
                                  settings.max_cut_share, settings.max_cut_share_difference)
    if not lengths.passed:
        return RejudgePair(cell, source, PairState.REFUSED, lengths.reason)
    stored = (source / _cell_path(cell) / "cell.json").read_text(encoding="utf-8")
    if stored != cell_file_text(StageRun(cell, AuditStage.JUDGE, settings, None)):
        return RejudgePair(cell, source, PairState.REFUSED,
                           "its cell.json does not match these settings and this code")
    return RejudgePair(cell, source, PairState.READY)


def rejudge_pairs(settings: GridSettings) -> list[RejudgePair]:
    """Every audit of the settings with its new judge. Only reads."""
    judge_of_rejudging(settings)
    return [_pair(cell, settings) for cell in grid_cells(settings)]


def _copied_files(pair: RejudgePair) -> Iterator[Path]:
    """The files of one copy, relative to the run folder."""
    folder = pair.source / _cell_path(pair.cell)
    files = [folder / "cell.json", *_order_files(pair.source, pair.cell)]
    for stage in COPIED_STAGES:
        files += sorted(path for path in (folder / stage.value).rglob("*") if path.is_file())
    # A stage counts as finished once this file exists, so it comes after the others.
    files.sort(key=lambda path: path.name == "finished.json")
    yield from (path.relative_to(pair.source) for path in files)


def _copy_one(source: Path, copy: Path, sha256: str) -> None:
    """One file, whole or not at all. An equal copy stays, and any other file is refused."""
    if not copy.exists():
        copy.parent.mkdir(parents=True, exist_ok=True)
        draft = copy.with_name(f".{copy.name}.copying")
        shutil.copyfile(source, draft)
        if _sha256(draft) != sha256:
            draft.unlink()
            raise StageCopyRefused(f"the copy of {source} does not hold the same bytes")
        os.replace(draft, copy)
    if _sha256(copy) != sha256:
        raise StageCopyRefused(f"{copy} is there already and differs from {source}")


def _copy_pair(pair: RejudgePair, settings: GridSettings) -> None:
    folder = settings.cell_folder(pair.cell)
    record = folder / COPY_RECORD_NAME
    try:
        check_stored_judge(folder / AuditStage.JUDGE.value, helper_family(judge_of(pair.cell)))
    except JudgedByAnotherModel as error:
        raise StageCopyRefused(str(error)) from error
    if folder.exists() and any(folder.iterdir()) and not record.exists():
        raise StageCopyRefused(f"{folder} holds an audit that was not copied here")
    hashes = {str(name): _sha256(pair.source / name) for name in _copied_files(pair)}
    write_once(record, json_text({"cell_id": pair.cell.cell_id, "judge_family": judge_of(pair.cell),
                                  "copied_from": pair.source.name, "sha256": hashes}))
    for name, sha256 in hashes.items():
        _copy_one(pair.source / name, settings.out_folder / name, sha256)


def copy_stored_stages(settings: GridSettings) -> list[RejudgePair]:
    """Copy every pair that is ready, and give back all pairs. A second call changes nothing."""
    pairs = rejudge_pairs(settings)
    ready = [pair for pair in pairs if pair.state is PairState.READY]
    if ready:
        with grid_folder_claimed(settings.out_folder):
            for pair in ready:
                _copy_pair(pair, settings)
    return pairs
