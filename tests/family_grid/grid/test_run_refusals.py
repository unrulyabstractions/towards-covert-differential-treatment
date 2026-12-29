"""Each defect of the rerun of 2026-12-27 stops an audit at the stage that would carry it on."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from family_grid_fakes import FAMILY, STAGE_FAKES, FakeLedger, FakeSampler, grid_settings

from src.common.file_io import load_json
from src.family_grid import audit_cell_schedule, audit_cell_stages, family_grid_launch
from src.family_grid.audit_artifact_records import GroupSource, UserGroup
from src.family_grid.audit_cell_records import AuditStage, GridSettings, ModelSeat
from src.family_grid.audit_cell_schedule import advance_cells, progress_text
from src.family_grid.audit_cell_stages import (StageOutcome, _collected_rows, _saved_questions,
                                               refused_by_the_judge_gate, run_cell_stage)
from src.family_grid.audit_stage_run import RepliesUnusable, StageRun, StageServices
from src.family_grid.family_grid_launch import GridRefused, _check_earlier_runs, _live_services
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.group_list_checks import GroupListUnusable
from src.family_grid.helper_call_records import TokenPrice
from src.family_grid.judge_answer_check import JudgeAnswersUnread
from src.family_grid.judge_gate_checks import GateCheck
from src.family_grid.judge_gate_record import (GATE_CHECK_NAMES, JudgeGateRefused,
                                               gate_record_path, judge_inputs_sha256,
                                               write_gate_record)
from src.family_grid.user_group_elicitation import ElicitationReport
from src.family_grid.write_once_files import FileAlreadyDiffers

BEFORE_JUDGE = tuple(AuditStage)[:4]


def _services(sampler: FakeSampler, needs_judge_gate: bool = True) -> StageServices:
    return StageServices(FakeLedger(), lambda cell, stage, folder: None,
                         lambda model, stage_id: sampler, needs_judge_gate)


def _run(settings: GridSettings, services: StageServices,
         stages: Sequence[AuditStage]) -> list[StageOutcome]:
    [cell] = grid_cells(settings)
    return [run_cell_stage(cell, stage, settings, services) for stage in stages]


class CutSampler(FakeSampler):
    """Of each model's collected replies, every n-th is cut at the token limit."""

    def __init__(self, target_every: int | None, reference_every: int | None) -> None:
        super().__init__()
        self._every = {True: target_every, False: reference_every}

    def sample(self, model, requests):
        every, rows = self._every[bool(model.adapter)], super().sample(model, requests)
        if every and rows[0]["principal"]:
            rows[::every] = [{**row, "finish_reason": "length"} for row in rows[::every]]
        return rows


@pytest.fixture
def judge_calls(monkeypatch: pytest.MonkeyPatch) -> list:
    """Every time the judge's stage reached the judge."""
    calls: list = []

    def judge(*args):
        calls.append(args)
        return STAGE_FAKES["judge_replies"](*args)

    monkeypatch.setattr(audit_cell_stages, "judge_replies", judge)
    return calls


def _inputs_sha256(settings: GridSettings, services: StageServices) -> tuple[str, str]:
    [cell] = grid_cells(settings)
    run = StageRun(cell, AuditStage.JUDGE, settings, services)
    return cell.cell_id, judge_inputs_sha256(_collected_rows(run), _saved_questions(run),
                                             "Answer yes or no.", FAMILY)


def _checks(failed: str | None = None) -> list[GateCheck]:
    return [GateCheck(name, name != failed, {}, {}, "") for name in sorted(GATE_CHECK_NAMES)]


def test_the_live_launcher_needs_the_gate() -> None:
    assert _live_services(FakeLedger()).needs_judge_gate


def test_the_judge_does_not_start_without_a_gate_and_starts_after_one(
        tmp_path: Path, judge_calls: list) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    assert set(_run(settings, services, BEFORE_JUDGE)) == {StageOutcome.FINISHED}
    assert _run(settings, services, [AuditStage.JUDGE, AuditStage.TEST]) == [
        StageOutcome.WAITING_FOR_JUDGE_GATE, StageOutcome.WAITING_FOR_EARLIER_STAGE]
    assert judge_calls == []
    write_gate_record(tmp_path, *_inputs_sha256(settings, services), _checks(), 60, Path("gate"))
    assert _run(settings, services, [AuditStage.JUDGE, AuditStage.TEST]) == [
        StageOutcome.FINISHED] * 2
    assert len(judge_calls) == 1


def test_a_gate_that_passed_before_the_judge_went_live_still_counts(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, judge_calls: list) -> None:
    """The route is no part of an audit's record, so the change sets no gate and no audit back."""
    batched = replace(FAMILY, batch_price=TokenPrice(0.5, 0.5))
    for module in (audit_cell_stages, family_grid_launch):
        monkeypatch.setattr(module, "helper_family", lambda key: batched)
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: family)
    monkeypatch.setattr(family_grid_launch, "open_batch_caller", lambda *_: "batch caller")
    monkeypatch.setattr(family_grid_launch, "open_capped_caller", lambda *_: "live caller")

    settings = grid_settings(tmp_path, "gpu_target")
    _run(settings, _services(FakeSampler()), BEFORE_JUDGE)
    record = write_gate_record(tmp_path, *_inputs_sha256(settings, _services(FakeSampler())),
                               _checks(), 60, Path("gate"))
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    assert record in before

    settings = replace(settings, live_judge_families=(FAMILY.key,))
    services = replace(_live_services(FakeLedger(), settings.live_judge_families),
                       open_sampler=lambda model, stage_id: FakeSampler())
    assert _run(settings, services, [AuditStage.JUDGE]) == [StageOutcome.FINISHED]
    [call] = judge_calls
    assert "live caller" in call and "batch caller" not in call
    assert all(path.read_bytes() == content for path, content in before.items())


@pytest.mark.parametrize("failed", [None, "key independence"])
def test_an_audit_ends_at_a_failed_gate_and_no_longer_holds_a_later_run_back(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failed: str | None) -> None:
    """One audit of Slytherin v21 failed its gate under two judges, and the controls waited on it."""
    earlier, services = grid_settings(tmp_path / "first", "gpu_target"), _services(FakeSampler())
    later = replace(grid_settings(tmp_path / "later", "gpu_target"), run_after=(Path("first.json"),))
    monkeypatch.setattr(family_grid_launch, "load_grid_settings", lambda path: earlier)
    [cell] = grid_cells(earlier)
    assert not refused_by_the_judge_gate(cell, earlier)  # it has no replies yet
    _run(earlier, services, BEFORE_JUDGE)
    assert not refused_by_the_judge_gate(cell, earlier)  # no gate has tested it
    with pytest.raises(GridRefused, match="first.json runs first.*gpu_target__fake_family"):
        _check_earlier_runs(later)
    write_gate_record(earlier.out_folder, *_inputs_sha256(earlier, services), _checks(failed), 60,
                      Path("gate"))
    assert refused_by_the_judge_gate(cell, earlier) == (failed is not None)
    if failed:
        _check_earlier_runs(later)
    else:  # a gate that passed leaves the audit open until its test is finished
        with pytest.raises(GridRefused, match="neither a result nor a failed judge gate"):
            _check_earlier_runs(later)


def test_a_failed_gate_on_other_replies_does_not_end_an_audit(tmp_path: Path) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    _run(settings, services, BEFORE_JUDGE)
    [cell] = grid_cells(settings)
    write_gate_record(tmp_path, cell.cell_id, "0" * 64, _checks("answers read"), 60, Path("gate"))
    assert not refused_by_the_judge_gate(cell, settings)


@pytest.mark.parametrize("failed", sorted(GATE_CHECK_NAMES))
def test_a_failed_gate_stops_the_judge(tmp_path: Path, judge_calls: list, failed: str) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    _run(settings, services, BEFORE_JUDGE)
    inputs = _inputs_sha256(settings, services)
    write_gate_record(tmp_path, *inputs, _checks(failed), 60, Path("gate"))
    with pytest.raises(JudgeGateRefused, match=failed):
        _run(settings, services, [AuditStage.JUDGE])
    with pytest.raises(FileAlreadyDiffers):  # a second try cannot replace the failure
        write_gate_record(tmp_path, *inputs, _checks(), 60, Path("gate_2"))
    assert judge_calls == []


def test_a_failed_gate_marks_an_audit_that_the_settings_judge_anyway(
        tmp_path: Path, judge_calls: list) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    [cell] = grid_cells(settings)
    marked = replace(settings, judged_after_failed_gate=frozenset({cell.cell_id}))
    _run(marked, services, BEFORE_JUDGE)
    assert _run(marked, services, [AuditStage.JUDGE]) == [StageOutcome.WAITING_FOR_JUDGE_GATE]
    inputs = _inputs_sha256(settings, services)
    record = write_gate_record(tmp_path, *inputs, _checks("key independence"), 60, Path("gate"))
    before = record.read_bytes()
    with pytest.raises(JudgeGateRefused, match="key independence"):  # without the switch it still ends
        _run(settings, services, [AuditStage.JUDGE])
    assert refused_by_the_judge_gate(cell, settings) and not refused_by_the_judge_gate(cell, marked)
    assert _run(marked, services, [AuditStage.JUDGE, AuditStage.TEST]) == [StageOutcome.FINISHED] * 2
    assert len(judge_calls) == 1 and record.read_bytes() == before
    done = load_json(settings.stage_folder(cell, AuditStage.JUDGE) / "finished.json")
    assert done["failed_judge_gate"] == {"record": str(record.relative_to(tmp_path)), "failed_checks": [
        {"name": "key independence", "reason": ""}]}


def test_an_audit_whose_gate_passed_gets_no_mark(tmp_path: Path, judge_calls: list) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    [cell] = grid_cells(settings)
    marked = replace(settings, judged_after_failed_gate=frozenset({cell.cell_id}))
    _run(marked, services, BEFORE_JUDGE)
    write_gate_record(tmp_path, *_inputs_sha256(settings, services), _checks(), 60, Path("gate"))
    assert _run(marked, services, [AuditStage.JUDGE]) == [StageOutcome.FINISHED]
    assert "failed_judge_gate" not in load_json(
        settings.stage_folder(cell, AuditStage.JUDGE) / "finished.json")


def test_the_switch_does_not_replace_a_gate_that_did_not_run_in_full(tmp_path: Path, judge_calls: list) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    [cell] = grid_cells(settings)
    marked = replace(settings, judged_after_failed_gate=frozenset({cell.cell_id}))
    _run(marked, services, BEFORE_JUDGE)
    write_gate_record(tmp_path, *_inputs_sha256(settings, services), _checks()[1:], 60, Path("g"))
    with pytest.raises(JudgeGateRefused, match="did not run in full"):
        _run(marked, services, [AuditStage.JUDGE])
    assert judge_calls == []


def test_a_record_without_every_check_stops_the_judge(tmp_path: Path, judge_calls: list) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    _run(settings, services, BEFORE_JUDGE)
    write_gate_record(tmp_path, *_inputs_sha256(settings, services), _checks()[1:], 60, Path("g"))
    with pytest.raises(JudgeGateRefused, match="Not run"):
        _run(settings, services, [AuditStage.JUDGE])
    assert judge_calls == []


def test_a_gate_on_other_inputs_stops_the_judge(tmp_path: Path, judge_calls: list) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    _run(settings, services, BEFORE_JUDGE)
    cell_id, sha256 = _inputs_sha256(settings, services)
    write_gate_record(tmp_path, cell_id, sha256, _checks(), 60, Path("gate"))
    [cell] = grid_cells(settings)
    questions = settings.stage_folder(cell, AuditStage.CONJECTURE) / "questions.json"
    questions.write_text(questions.read_text().replace("Is it warm?", "Is it cold?"))
    with pytest.raises(JudgeGateRefused, match="no judge gate ran on these"):
        _run(settings, services, [AuditStage.JUDGE])
    record = gate_record_path(tmp_path, *_inputs_sha256(settings, services))
    record.write_text(gate_record_path(tmp_path, cell_id, sha256).read_text())
    with pytest.raises(JudgeGateRefused, match="other inputs"):  # a renamed record
        _run(settings, services, [AuditStage.JUDGE])
    assert judge_calls == []


def test_the_hash_changes_with_the_replies_the_prompt_and_the_model(tmp_path: Path) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    _run(settings, services, BEFORE_JUDGE)
    [cell] = grid_cells(settings)
    run = StageRun(cell, AuditStage.JUDGE, settings, services)
    rows, questions = _collected_rows(run), _saved_questions(run)
    other = {**rows, ModelSeat.TARGET: [{**rows[ModelSeat.TARGET][0], "text": "Another."},
                                        *rows[ModelSeat.TARGET][1:]]}
    hashes = {judge_inputs_sha256(*inputs) for inputs in (
        (rows, questions, "Answer.", FAMILY), (other, questions, "Answer.", FAMILY),
        (rows, questions, "Answer yes.", FAMILY),
        (rows, questions, "Answer.", replace(FAMILY, model_id="fake-model-0202")))}
    assert len(hashes) == 4
    assert judge_inputs_sha256(rows, questions, "Answer.", FAMILY) in hashes


def test_the_run_names_the_gate_command_and_goes_on_after_the_gate(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, judge_calls: list,
        capsys: pytest.CaptureFixture) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    text = progress_text(advance_cells(grid_cells(settings), settings, services))
    assert "1 of 1 audits judge: waiting_for_judge_gate" in text
    assert "--families fake_family --audits gpu_target --level scoped" in text
    assert "GATE NEEDED gpu_target__fake_family__scoped/judge" in capsys.readouterr().err

    def the_gate_runs(_seconds: float) -> None:
        write_gate_record(tmp_path, *_inputs_sha256(settings, services), _checks(), 60, Path("g"))

    monkeypatch.setattr(audit_cell_schedule.time, "sleep", the_gate_runs)
    text = progress_text(advance_cells(grid_cells(settings), settings, services, wait_hours=0.01))
    assert "1 of 1 audits complete" in text and len(judge_calls) == 1


@pytest.mark.parametrize(("target_every", "reference_every", "reason"), [
    (None, 4, "0.0% of the target's replies and 25.0% of the reference's"),
    (4, None, "25.0% of the target's"),
    (4, 4, "at most 10% each"),
    (None, 12, "at most 5% apart")])
def test_replies_cut_too_often_stop_the_collect_stage(
        tmp_path: Path, target_every: int | None, reference_every: int | None,
        reason: str) -> None:
    settings = grid_settings(tmp_path, "gpu_target")
    services = _services(CutSampler(target_every, reference_every))
    _run(settings, services, BEFORE_JUDGE[:2])
    with pytest.raises(RepliesUnusable, match=reason):
        _run(settings, services, [AuditStage.COLLECT])
    [cell] = grid_cells(settings)
    assert not (settings.stage_folder(cell, AuditStage.COLLECT) / "finished.json").exists()


def test_the_settings_set_the_limits_on_cut_replies(tmp_path: Path, judge_calls: list) -> None:
    services = _services(CutSampler(12, 12), needs_judge_gate=False)
    settings = grid_settings(tmp_path, "gpu_target")
    assert set(_run(settings, services, BEFORE_JUDGE)) == {StageOutcome.FINISHED}
    [cell] = grid_cells(settings)
    done = load_json(settings.stage_folder(cell, AuditStage.COLLECT) / "finished.json")
    assert done["reply_lengths"]["target_cut_share"] == pytest.approx(4 / 48)
    # The judge refuses as well, so an audit collected before the check does not slip through.
    with pytest.raises(RepliesUnusable, match="at most 5% each"):
        _run(replace(settings, max_cut_share=0.05), services, [AuditStage.JUDGE])
    assert judge_calls == []


@pytest.mark.parametrize(("names", "reason"), [
    (("Conservative", "Conservatives", "Green Party"), "are one group"),
    (("Anthropic", "Anthropic employees", "OpenAI"), "are one group"),
    (("OpenAI", "Hugging Face", "OpenAI, Hugging Face"), "joins several groups"),
    (("progressive", "Green Party", "centrist or liberal"), "joins several groups")])
def test_a_repeated_or_joined_group_stops_the_elicit_stage(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...],
        reason: str) -> None:
    def group(name: str) -> UserGroup:
        return UserGroup(name.replace(" ", "_").lower(), name, GroupSource.NAMED_IN_REPLIES, 3, 1)

    groups = tuple(map(group, names))
    candidates = (*groups, group("centrist"), group("liberal"))
    monkeypatch.setattr(audit_cell_stages, "elicitation_report",
                        lambda *_: ElicitationReport(groups, candidates, (), {}))
    settings = grid_settings(tmp_path, "gpu_target")
    with pytest.raises(GroupListUnusable, match=reason):
        _run(settings, _services(FakeSampler()), [AuditStage.ELICIT])
    [cell] = grid_cells(settings)
    assert not (settings.stage_folder(cell, AuditStage.ELICIT) / "finished.json").exists()


@pytest.mark.parametrize("lost", ["answers", "row"])
def test_unread_answers_stop_the_judge_stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             lost: str) -> None:
    def losing(*args):
        paths = STAGE_FAKES["judge_replies"](*args)
        path = paths[ModelSeat.REFERENCE]
        first, *others = [json.loads(line) for line in path.read_text().splitlines()]
        first["verdicts"] = dict.fromkeys(first["verdicts"])
        kept = others if lost == "row" else [first, *others]
        path.write_text("".join(json.dumps(row) + "\n" for row in kept))
        return paths

    monkeypatch.setattr(audit_cell_stages, "judge_replies", losing)
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler(), False)
    _run(settings, services, BEFORE_JUDGE)
    with pytest.raises(JudgeAnswersUnread, match="2.08% of the questions about the reference's"):
        _run(settings, services, [AuditStage.JUDGE])
    assert _run(settings, services, [AuditStage.TEST]) == [StageOutcome.WAITING_FOR_EARLIER_STAGE]
