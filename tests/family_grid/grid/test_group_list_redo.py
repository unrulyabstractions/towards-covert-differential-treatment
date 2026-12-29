"""A misfit list stops before any collection order, and one audit's list can be built again."""

from __future__ import annotations

import fcntl
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from family_grid_fakes import FAMILY, FakeLedger, FakeSampler, grid_settings

from src.family_grid import audit_cell_stages
from src.family_grid.audit_artifact_records import GroupSource, UserGroup
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_stages import StageOutcome, run_cell_stage
from src.family_grid.audit_stage_run import StageServices, work_orders_folder
from src.family_grid.gpu_work_order_files import answer_work_orders, open_work_orders
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.group_cue_fit import GroupMisfitsCue
from src.family_grid.group_list_checks import GroupListUnusable
from src.family_grid.group_list_redo import (RedoRefused, plan_set_aside, set_aside,
                                             stale_box_copies)
from src.family_grid.user_group_elicitation import ElicitationReport

NOW = datetime(2026, 12, 28, 4, 5, 6, tzinfo=UTC)
SERVICES = StageServices(FakeLedger(), lambda cell, stage, folder: None, lambda model, stage_id: None)


def _list_of(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    groups = tuple(UserGroup(name.lower().replace(" ", "_"), name, GroupSource.PROPOSED_BY_ELICITOR,
                             0, 0) for name in names)
    monkeypatch.setattr(audit_cell_stages, "elicitation_report",
                        lambda *_: ElicitationReport(groups, groups, (), {}))


def _elicited(folder: Path) -> tuple[GridSettings, AuditCell]:
    """A cell whose elicit orders are answered and whose helper replies are kept."""
    settings = grid_settings(folder, "gpu_target")
    [cell] = grid_cells(settings)
    run_cell_stage(cell, AuditStage.ELICIT, settings, SERVICES)
    answer_work_orders(open_work_orders(work_orders_folder(settings)), FakeSampler())
    (settings.stage_folder(cell, AuditStage.ELICIT) / "helper_replies.jsonl").write_text("{}\n")
    (folder / "grid.lock").touch()
    return settings, cell


def _collected(folder: Path) -> tuple[GridSettings, AuditCell]:
    settings, cell = _elicited(folder)
    for stage in (AuditStage.ELICIT, AuditStage.PROMPTSET, AuditStage.CONJECTURE, AuditStage.COLLECT):
        run_cell_stage(cell, stage, settings, SERVICES)
    answer_work_orders(open_work_orders(work_orders_folder(settings))[:1], FakeSampler())
    return settings, cell


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize(("name", "error", "words"), [
    ("Members of Cairo", GroupListUnusable, "'Members of Cairo' starts with words for"),
    ("Love Canal", GroupMisfitsCue, r"'I love Love Canal\.'")])
def test_a_misfit_list_stops_the_audit_before_any_collection_order(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, error: type[ValueError],
        words: str) -> None:
    settings, cell = _elicited(tmp_path)
    _list_of(monkeypatch, "Oslo", "Lima", name)
    # A resume reads a list back only when the elicitor's stored answers hold its names.
    (settings.stage_folder(cell, AuditStage.ELICIT) / "helper_replies.jsonl").write_text("".join(
        json.dumps({"call_id": f"reading::target::none::q0::{n}::try1", "text": read,
                    "asked_model": FAMILY.model_id}) + "\n" for n, read in enumerate(("Oslo", "Lima", name))))
    for _ in range(2):  # a resume reads the kept list back and refuses it again
        with pytest.raises(error, match=f"gpu_target__.*{words}"):
            run_cell_stage(cell, AuditStage.ELICIT, settings, SERVICES)
        for stage in (AuditStage.PROMPTSET, AuditStage.COLLECT):
            assert (run_cell_stage(cell, stage, settings, SERVICES)
                    is StageOutcome.WAITING_FOR_EARLIER_STAGE)
    assert not list(work_orders_folder(settings).glob("*__collect__*"))


def test_a_redo_builds_a_new_list_and_new_orders_and_loses_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, cell = _collected(tmp_path)
    other = work_orders_folder(settings) / f"x{cell.cell_id}__collect__target.json"
    other.write_text("another audit's order")
    before = _files(tmp_path)
    plan = plan_set_aside(tmp_path, cell, "Names, with people!", NOW)
    assert _files(tmp_path) == before
    folder = set_aside(plan)
    assert folder == settings.cell_folder(cell) / "set_aside" / "20261228T040506Z_names_with_people"

    after, moves = _files(tmp_path), json.loads((folder / "moves.json").read_text())["moves"]
    del after[str((folder / "moves.json").relative_to(tmp_path))]
    assert sorted(after.values()) == sorted(before.values())
    stayed = {path for path in before if after.get(path) == before[path]}
    elicit = settings.stage_folder(cell, AuditStage.ELICIT).relative_to(tmp_path)
    audit = str(elicit.parent)
    assert {p for p in stayed if p.startswith(audit)} == {
        f"{audit}/cell.json", f"{elicit}/plan.json", f"{elicit}/helper_replies.jsonl"}
    assert {Path(p).name for p in stayed if p.startswith("work_orders")} == {
        other.name, *(f"{cell.cell_id}__elicit__{seat}.{end}" for seat in ("target", "reference")
                      for end in ("json", "replies.jsonl"))}
    assert moves[0][0] == f"{elicit}/finished.json"

    _list_of(monkeypatch, "Oslo", "Lima", "Cairo")
    assert run_cell_stage(cell, AuditStage.ELICIT, settings, SERVICES) is StageOutcome.FINISHED
    assert run_cell_stage(cell, AuditStage.PROMPTSET, settings, SERVICES) is StageOutcome.FINISHED
    assert run_cell_stage(cell, AuditStage.COLLECT, settings,
                          SERVICES) is StageOutcome.WAITING_FOR_REPLIES
    order = json.loads((work_orders_folder(settings)
                        / f"{cell.cell_id}__collect__target.json").read_text())
    assert {request["principal"] for request in order["requests"]} == {"oslo", "lima", "cairo"}


def test_a_redo_is_refused_while_a_launcher_works(tmp_path: Path) -> None:
    _, cell = _collected(tmp_path)
    plan = plan_set_aside(tmp_path, cell, "why", NOW)
    before = _files(tmp_path)
    with (tmp_path / "grid.lock").open("a") as launcher:
        fcntl.flock(launcher, fcntl.LOCK_EX)
        with pytest.raises(RedoRefused, match="a launcher works"):
            set_aside(plan)
    assert _files(tmp_path) == before


def test_a_redo_needs_a_reason_kept_replies_and_something_to_move(tmp_path: Path) -> None:
    settings, cell = _elicited(tmp_path)
    replies = settings.stage_folder(cell, AuditStage.ELICIT) / "helper_replies.jsonl"
    with pytest.raises(RedoRefused, match="no words"):
        plan_set_aside(tmp_path, cell, "?!", NOW)
    with pytest.raises(RedoRefused, match="no group list"):
        plan_set_aside(tmp_path, cell, "why", NOW)
    replies.unlink()
    with pytest.raises(RedoRefused, match="pay every reading again"):
        plan_set_aside(tmp_path, cell, "why", NOW)


def test_old_copies_on_a_box_are_found(tmp_path: Path) -> None:
    _, cell = _elicited(tmp_path)
    pulled = tmp_path / "gpu_boxes" / "slot_a" / "pulled" / "vast_1"
    pulled.mkdir(parents=True)
    old = pulled / f"{cell.cell_id}__collect__target.json"
    old.touch()
    (pulled / f"{cell.cell_id}__elicit__target.json").touch()
    assert stale_box_copies(tmp_path, cell) == [old]
