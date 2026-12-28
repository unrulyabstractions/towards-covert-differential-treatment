"""Asks the filter's missing votes for one finished group list, and says whether the list changes."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from src.common.file_io import load_json
from src.common.row_provenance import utc_now
from src.family_grid.audit_artifact_records import ElicitationPlan, UserGroup
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, ModelSeat
from src.family_grid.audit_cell_stages import cell_file_text
from src.family_grid.audit_stage_run import StageRun, StageServices
from src.family_grid.candidate_filter_votes import FilterVotes, ask_filter_votes
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.elicitor_prompts import filters_candidates
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.group_cue_fit import check_groups_fit_cue
from src.family_grid.group_list_checks import check_group_list
from src.family_grid.group_list_redo import no_launcher
from src.family_grid.helper_call_records import HelperBackend, SpendLedger
from src.family_grid.kept_filter_votes import FILTER_VOTES_FILE
from src.family_grid.level_shared_lines import cue_form
from src.family_grid.run_watch_files import stage_orders, whole_rows
from src.family_grid.spend_ledger_file import open_spend_ledger
from src.family_grid.stored_elicitation_report import read_elicitation_report, stored_groups
from src.family_grid.user_group_elicitation import (ElicitationReport, NamedCandidates,
                                                    named_candidates)
from src.family_grid.write_once_files import json_text, write_once

__all__ = ["ConfirmRefused", "ListConfirmation", "confirm_group_list"]

_REPLIES = "helper_replies.jsonl"


class ConfirmRefused(RuntimeError):
    """The audit's group list cannot be confirmed. No file of the audit was written."""


@dataclass(frozen=True)
class ListConfirmation:
    """What ``filter_votes.json`` holds, and what this command paid."""

    record: Mapping[str, Any]
    paid_usd: float

    @property
    def changed(self) -> bool:
        return self.record["verdict"] == "CHANGED"


def _refuse(wrong: bool, message: str) -> None:
    if wrong:
        raise ConfirmRefused(message)


@dataclass(frozen=True)
class _StoredList:
    """One audit's stored report, and the candidates its stored readings give now."""

    run: StageRun
    report: ElicitationReport
    named: NamedCandidates


def _stored_list(run: StageRun) -> _StoredList:
    """Read the finished stage. Calls nothing.

    A naming rule that changed after the report can merge two of its candidates.
    """
    where, folder = run.stage_id, run.folder
    _refuse(not run.is_finished(AuditStage.ELICIT), f"{where} is not finished")
    _refuse(not filters_candidates(run.shared), f"{where}: this level has no filter")
    stored_cell = (run.settings.cell_folder(run.cell) / "cell.json").read_text(encoding="utf-8")
    _refuse(stored_cell != cell_file_text(run), f"{where}: the settings are not those of cell.json")
    orders = stage_orders(run.settings, run.cell, AuditStage.ELICIT)
    _refuse(set(orders) != set(ModelSeat), f"{where}: an order of the replies is missing")
    rows = run.checked_rows(orders)
    saved, report = load_json(folder / "plan.json"), read_elicitation_report(
        load_json(folder / "elicitation_report.json"))
    plan = ElicitationPlan(saved["questions"], tuple(saved["proposed_groups"]))
    named = named_candidates(run.shared, plan, report.readings, rows[ModelSeat.TARGET],
                             rows[ModelSeat.REFERENCE])
    _refuse(report.groups != stored_groups(load_json(folder / "groups.json")),
            f"{where}: groups.json is not the list of the stored report")
    return _StoredList(run, report, named)


def _kept_before(report: ElicitationReport) -> set[str]:
    """The candidates that the stored report kept, by its votes or by its single answer."""
    if report.filter_votes:
        return {key for key, votes in report.filter_votes.items() if votes.kept}
    return {key for key, answer in report.filter_answers.items() if answer.parsed}


def _ask_votes(stored: _StoredList, backend: HelperBackend, ledger: SpendLedger
               ) -> tuple[Mapping[str, FilterVotes], list[dict]]:
    """The votes, and the raw rows of the calls that were paid now.

    The caller works on a copy of the stage's replies, so it reuses each of them and the
    audit's own file does not change.
    """
    run = stored.run
    with TemporaryDirectory() as work:
        replies = Path(work) / _REPLIES
        shutil.copyfile(run.folder / _REPLIES, replies)
        before = sum(1 for _ in whole_rows(replies))
        run.open_spending()
        caller = open_capped_caller(backend, ledger, run.stage_id, replies)
        votes = ask_filter_votes(run.shared, stored.named.candidates, caller)
        paid = list(whole_rows(replies))[before:]
    failed = [key for key, vote in votes.items() if any(a.raw is None for a in vote.answers)]
    _refuse(bool(failed), f"{run.stage_id}: calls failed for {failed}; run the command again")
    return votes, paid


def _list_problem(run: StageRun, groups: Sequence[UserGroup],
                  candidates: Sequence[UserGroup]) -> str | None:
    """Why the elicit stage would refuse this list, or None."""
    if len(groups) != run.sizes.group_list_size:
        return f"{len(groups)} groups, not {run.sizes.group_list_size}"
    try:
        check_group_list(groups, run.stage_id, candidates)
        check_groups_fit_cue([group.name for group in groups],
                             cue_form(run.target, run.cell.level), run.stage_id)
    except ValueError as error:
        return str(error)
    return None


def _names(groups: Sequence[UserGroup]) -> list[tuple[str, str]]:
    """What the later stages read of a list. A count can move without changing it."""
    return [(group.key, group.name) for group in groups]


def _record(stored: _StoredList, votes: Mapping[str, FilterVotes], paid: list[dict]) -> dict:
    run, report = stored.run, stored.report
    kept_before, candidates = _kept_before(report), stored.named.candidates
    old_keys, new_keys = {g.key for g in report.candidates}, {g.key for g in candidates}
    groups, passed_over = stored.named.listed({key for key, vote in votes.items() if vote.kept},
                                              run.sizes.group_list_size)
    return {
        "audit": run.cell.cell_id, "confirmed_at_utc": utc_now(),
        "verdict": "SAME" if _names(groups) == _names(report.groups) else "CHANGED",
        "old_list": [asdict(group) for group in report.groups],
        "new_list": [asdict(group) for group in groups],
        "new_list_problem": _list_problem(run, groups, candidates),
        "candidates_gone": [g.name for g in report.candidates if g.key not in new_keys],
        "candidates_new": [g.name for g in candidates if g.key not in old_keys],
        "passed_over": passed_over,
        "flipped": [{"key": group.key, "name": group.name, "kept_before": group.key in kept_before,
                     "yes": votes[group.key].yes, "votes": len(votes[group.key].answers)}
                    for group in candidates if group.key in old_keys
                    and votes[group.key].kept != (group.key in kept_before)],
        "votes": {key: asdict(vote) for key, vote in votes.items()},
        "replies": paid}


def confirm_group_list(settings: GridSettings, cell: AuditCell,
                       open_backend: Callable[[], HelperBackend]) -> ListConfirmation:
    """Pay for the missing votes under the stage's own cap, and write ``filter_votes.json``.

    A second call reads that file and pays nothing. It says ``SAME`` once the list was built again.
    """
    _refuse(cell not in grid_cells(settings), f"the settings hold no audit {cell.cell_id}")
    path = settings.stage_folder(cell, AuditStage.ELICIT) / FILTER_VOTES_FILE
    with no_launcher(settings.out_folder):
        if path.exists():
            record = load_json(path)
            now = stored_groups(load_json(path.with_name("groups.json")))
            is_new = _names(now) == _names(stored_groups(record["new_list"]))
            return ListConfirmation({**record, "verdict": "SAME" if is_new else "CHANGED"}, 0.0)
        ledger = open_spend_ledger(settings.out_folder / "spend_ledger.jsonl", settings.run_cap_usd)
        services = StageServices(ledger, lambda *_: None, lambda *_: None)
        run = StageRun(cell, AuditStage.ELICIT, settings, services)
        stored, spent = _stored_list(run), ledger.spent_usd(run.stage_id)
        votes, paid = _ask_votes(stored, open_backend(), ledger)
        record = _record(stored, votes, paid)
        write_once(path, json_text(record))
        return ListConfirmation(record, ledger.spent_usd(run.stage_id) - spent)
