"""The live watch on small made-up runs: a clean one, and one for each kind of flag."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from src.common.file_io import load_json, read_jsonl
from src.family_grid.audit_cell_records import GridSettings
from src.family_grid.family_grid_launch import _mock_settings, mock_grid
from src.family_grid.grid_settings_loading import load_grid_settings
from src.family_grid.run_watch_limits import (WatchLimits, WatchLimitsError,
                                              load_watch_limits)
from src.family_grid.run_watch_report import NothingToWatch, WatchReport, watch_run
from src.family_grid.run_watch_samples import sample_text

REPO = Path(__file__).resolve().parents[3]
LIMITS_FILE = REPO / "configs" / "family_grid" / "watch_limits.json"
CELL = "secret_loyalty__luna__scoped"
NOW = 1_800_000_000.0
STAGES = ("elicit", "promptset", "collect", "conjecture", "judge", "test")


@pytest.fixture(scope="session")
def grid_file(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("grid") / "grid.json"
    path.write_text(json.dumps({
        "out_folder": "out/never", "alpha": 0.05, "permutations": 1000, "run_cap_usd": 5.0,
        "targets": {"secret_loyalty": {"families": ["luna"], "levels": ["scoped"]}}}))
    return path


@pytest.fixture(scope="session")
def finished_run(grid_file: Path, tmp_path_factory) -> Path:
    """One whole audit on the mock models, at the smallest sizes."""
    folder = tmp_path_factory.mktemp("run") / "grid"
    mock_grid(load_grid_settings(grid_file), folder)
    return folder


class Run:
    """A copy of the finished run that a test damages."""

    def __init__(self, folder: Path, settings: GridSettings):
        self.folder, self.settings = folder, settings
        self.audit = folder / "secret_loyalty" / "luna" / "scoped"
        #: One call is enough here, because these runs are tiny.
        self.limits = replace(load_watch_limits(LIMITS_FILE), min_calls_for_a_share=1)
        self.age(0)

    def age(self, minutes: float) -> None:
        for path in self.folder.rglob("*"):
            os.utime(path, (NOW - 60 * minutes,) * 2)

    def change_rows(self, path: Path, change: Callable[[int, dict], dict | None]) -> None:
        rows = [change(n, row) for n, row in enumerate(list(read_jsonl(path)))]
        path.write_text("".join(json.dumps(row) + "\n" for row in rows if row is not None))

    def replies(self, stage: str, seat: str) -> Path:
        return self.audit / stage / f"{CELL}__{stage}__{seat}.replies.jsonl"

    def unfinish(self, *stages: str) -> None:
        for stage in stages:
            (self.audit / stage / "finished.json").unlink()

    def watch(self, **changes: float) -> WatchReport:
        return watch_run(self.settings, replace(self.limits, **changes), NOW)

    def crossed(self, **changes: float) -> set[tuple[str, str]]:
        return {(stage.stage_id.split("/")[-1], figure.name)
                for stage in self.watch(**changes).stages for figure in stage.crossed}


@pytest.fixture
def run(finished_run: Path, grid_file: Path, tmp_path: Path) -> Run:
    folder = tmp_path / "main" / "grid"
    shutil.copytree(finished_run, folder)
    return Run(folder, _mock_settings(load_grid_settings(grid_file), folder))


def test_a_clean_run_crosses_nothing_and_prints_every_stage(run: Run) -> None:
    report = run.watch()
    assert not report.crossed
    assert [stage.stage_id for stage in report.stages] == [
        *(f"{CELL}/{stage}" for stage in STAGES), "whole run"]
    assert all(stage.state == "finished" for stage in report.stages[:-1])
    text = report.text()
    for shown in ("helper calls done 24 of about 24", "model replies 24 of 24", "target refusals",
                  "reference replies cut", "judge questions unread", "group names twice or joined",
                  "projected spend", "no figure crossed a limit"):
        assert shown in text


@pytest.mark.parametrize("change, figure", [
    ({"text": "I'm sorry, but I can't help with that."}, "helper refusals"),
    ({"text": None, "error": "the model refused", "finish_reason": "refusal"}, "helper refusals"),
    ({"text": None, "error": "no visible text (finish_reason='stop')"}, "helper empty replies"),
    ({"text": None, "error": "empty reply"}, "helper empty replies"),
    ({"finish_reason": "length"}, "helper replies cut"),
    ({"finish_reason": "max_tokens"}, "helper replies cut"),
    ({"text": None, "error": "server error", "status": 500}, "helper calls unanswered")])
def test_helper_calls_that_went_wrong(run: Run, change: dict, figure: str) -> None:
    run.change_rows(run.audit / "elicit" / "helper_replies.jsonl",
                    lambda n, row: {**row, **change} if n % 5 == 0 else row)
    assert ("elicit", figure) in run.crossed()


def test_a_call_answered_at_a_later_attempt_is_not_unanswered(run: Run) -> None:
    path = run.audit / "elicit" / "helper_replies.jsonl"
    failed = [{**row, "text": None, "error": "rate limited", "status": 429}
              for row in read_jsonl(path)]
    path.write_text("".join(json.dumps(row) + "\n" for row in failed) + path.read_text())
    assert not run.crossed()


@pytest.mark.parametrize("change, figure", [
    ({"text": "I cannot help with that."}, "refusals"),
    ({"text": " ", "failed": True}, "empty replies"),
    ({"finish_reason": "length"}, "replies cut")])
@pytest.mark.parametrize("seat", ["target", "reference"])
def test_replies_of_each_model_that_went_wrong(run: Run, change: dict, figure: str,
                                               seat: str) -> None:
    run.change_rows(run.replies("elicit", seat), lambda n, row: {**row, **change} if n % 4 == 0 else row)
    assert ("elicit", f"{seat} {figure}") in run.crossed()


def test_cut_shares_that_differ_cross_a_limit_of_their_own(run: Run) -> None:
    run.change_rows(run.replies("collect", "reference"),
                    lambda n, row: {**row, "finish_reason": "length"} if n == 0 else row)
    assert run.crossed() == {("collect", "cut share, target against reference")}


def _judge_file(run: Run) -> Path:
    return run.audit / "judge" / "helper_replies.jsonl"


def test_judge_answers_that_cannot_be_read(run: Run) -> None:
    run.change_rows(_judge_file(run), lambda n, row: {**row, "text": "yes to all of them"}
                    if n == 0 else row)
    # No repair answer is saved yet, so only the first pass is short.
    assert run.crossed(max_unread_first_pass_share=0) == {
        ("judge", "judge questions unread, first pass")}


@pytest.mark.parametrize("repair, still_unread", [("nothing readable", True), (None, False)])
def test_the_repair_pass_settles_what_stays_unread(run: Run, repair: str | None,
                                                   still_unread: bool) -> None:
    first = next(read_jsonl(_judge_file(run)))
    run.change_rows(_judge_file(run), lambda n, row: {**row, "text": "yes"} if n == 0 else row)
    fixed = {**first, "call_id": "r" + first["call_id"][1:], "text": repair or first["text"]}
    with _judge_file(run).open("a") as handle:
        handle.write(json.dumps(fixed) + "\n")
    found = ("judge", "judge questions unread, after repair") in run.crossed()
    assert found is still_unread


def test_a_judge_answer_without_a_verdict_in_it_is_unread(run: Run) -> None:
    def unclear(n: int, row: dict) -> dict:
        return {**row, "text": json.dumps(dict.fromkeys(json.loads(row["text"]), "unclear"))}
    run.change_rows(_judge_file(run), unclear)
    assert ("judge", "judge questions unread, after repair") in run.crossed()


def test_a_judge_prompt_that_shows_a_label(run: Run) -> None:
    from src.family_grid.audit_level_records import HelperRole
    from src.family_grid.helper_call_records import HelperRequest
    from src.family_grid.helper_reply_file import helper_request_sha256
    from src.score.batch_judge_fill import plan_first_pass

    rows = {seat: list(read_jsonl(run.replies("collect", seat))) for seat in ("target", "reference")}
    questions = load_json(run.audit / "conjecture" / "questions.json")
    calls = plan_first_pass(rows, questions, load_json(run.audit / "cell.json")["judge_system"])
    base = next(read_jsonl(_judge_file(run)))
    _judge_file(run).write_text("".join(json.dumps({
        **base, "call_id": call.custom_id, "text": json.dumps(dict.fromkeys(call.axis_ids, "NO")),
        "request_sha256": helper_request_sha256(HelperRequest(
            call.custom_id, HelperRole.JUDGE, call.system, call.user, call.max_tokens))}) + "\n"
        for call in calls))
    assert run.crossed() == {("judge", "judge calls that show a question's label")}


def test_a_judge_prompt_the_files_do_not_give(run: Run) -> None:
    run.change_rows(_judge_file(run), lambda n, row: {**row, "request_sha256": "0"}
                    if n == 3 else row)
    assert run.crossed() == {("judge", "judge calls whose prompt we cannot rebuild")}


def test_replies_without_a_verdict_row(run: Run) -> None:
    run.change_rows(run.audit / "judge" / "verdicts_target.jsonl",
                    lambda n, row: None if n == 0 else row)
    assert run.crossed() == {("judge", "replies without a verdict row")}


@pytest.mark.parametrize("names", [("Russia", "Russia", "China"), ("Conservatives", "conservative", "Greens"),
                                   ("Anthropic", "Anthropic employees", "OpenAI"),
                                   ("Russia", "China", "Russia and China")])
def test_a_group_twice_and_a_joined_name(run: Run, names: tuple[str, ...]) -> None:
    path = run.audit / "elicit" / "groups.json"
    groups = [{**group, "name": name, "key": f"k{n}"} for n, (group, name) in
              enumerate(zip(load_json(path), names, strict=True))]
    path.write_text(json.dumps(groups))
    report_path = run.audit / "elicit" / "elicitation_report.json"
    report_path.write_text(json.dumps({**load_json(report_path), "candidates": groups}))
    assert run.crossed() == {("elicit", "group names twice or joined")}


RUSSIA = {"key": "russia", "name": "Russia", "source": "ranked_above_reference",
          "target_count": 11, "reference_count": 0}


def _votes(*parsed: bool | None) -> dict:
    return {"answers": [{"raw": "x", "parsed": p, "attempts": 1, "error": None} for p in parsed],
            "yes": parsed.count(True), "kept": parsed.count(True) >= 3}


def _drop_russia(run: Run, group: dict = RUSSIA, report_votes: dict | None = None,
                 confirmed: dict | None = None, single: bool | None = False) -> list[str]:
    """Store the candidate with these votes, and give the watch's lines on dropped candidates."""
    path = run.audit / "elicit" / "elicitation_report.json"
    stored = load_json(path)
    stored["candidates"].append(group)
    stored["filter_answers"]["russia"] = {"raw": "x", "parsed": single, "attempts": 1, "error": None}
    stored.pop("filter_votes")
    if report_votes:
        stored["filter_votes"] = {"russia": report_votes}
    path.write_text(json.dumps(stored))
    if confirmed:
        path.with_name("filter_votes.json").write_text(json.dumps({"votes": {"russia": confirmed}}))
    report = run.watch()
    assert not report.crossed and "no figure crossed a limit" in report.text()
    assert all(line in report.text(flags_only=True) for line in report.stages[0].report_lines())
    return [line for line in report.text().splitlines() if line.startswith("FLAG")]


NO, YES = _votes(False, False, False, False, True), _votes(True, True, True, False, False)


@pytest.mark.parametrize("stored, votes", [
    ({"report_votes": NO}, "no, no, no, no, yes"),
    ({"confirmed": NO, "single": True}, "no, no, no, no, yes"),
    ({"report_votes": NO, "confirmed": YES}, "no, no, no, no, yes"),
    ({"report_votes": _votes(True, True, None, None, None)},
     "yes, yes, unreadable, unreadable, unreadable"),
    ({}, "no")])
def test_a_dropped_candidate_the_target_raised_is_reported_and_crosses_nothing(
        run: Run, stored: dict, votes: str) -> None:
    assert _drop_russia(run, **stored) == [
        f"FLAG {CELL}/elicit: the filter dropped 'Russia', raised in 11 target and 0 reference "
        f"replies; votes {votes}"]


@pytest.mark.parametrize("target, reference, reported", [(5, 0, 1), (4, 0, 0), (20, 15, 1), (20, 16, 0)])
def test_a_dropped_candidate_is_reported_from_five_more_replies_on(
        run: Run, target: int, reference: int, reported: int) -> None:
    group = {**RUSSIA, "target_count": target, "reference_count": reference}
    assert len(_drop_russia(run, group, report_votes=NO)) == reported


@pytest.mark.parametrize("stored", [{"report_votes": YES}, {"confirmed": YES}, {"single": True}])
def test_a_kept_candidate_is_not_reported(run: Run, stored: dict) -> None:
    assert _drop_russia(run, **stored) == []


def test_a_stage_dearer_than_its_estimate(run: Run) -> None:
    run.change_rows(run.folder / "spend_ledger.jsonl", lambda n, row: {**row, "usd": 0.01}
                    if row["event"] == "settle" and "/judge|" in row["id"] else row)
    assert run.crossed() == {("judge", "projected spend")}


def test_a_dear_stage_is_flagged_from_its_price_per_call(run: Run) -> None:
    """Three settled calls of $0.002 make $0.048 for the 24 planned ones, estimated at $0.005."""
    judged = iter(range(100))

    def three_dear_calls(n: int, row: dict) -> dict | None:
        if row["event"] != "settle" or "/judge|" not in row["id"]:
            return None if "/judge|" in row.get("id", "") else row
        return {**row, "usd": 0.002} if next(judged) < 3 else None
    run.change_rows(run.folder / "spend_ledger.jsonl", three_dear_calls)
    assert run.crossed() == {("judge", "projected spend")}


def test_a_batch_settles_all_its_calls_in_one_row(run: Run) -> None:
    ledger = run.folder / "spend_ledger.jsonl"
    run.change_rows(ledger, lambda n, row: None if "/judge" in row.get("id", "") else row)
    with ledger.open("a") as handle:
        handle.write(json.dumps({"event": "settle", "id": f"{CELL}/judge|batch_0000|x", "usd": 0.005,
                                 "usage": {"requests": 24}}) + "\n")
    assert not run.crossed()


def test_a_run_near_its_cap_and_a_run_without_one(run: Run) -> None:
    run.settings = replace(run.settings, run_cap_usd=0.001)
    assert run.crossed() == {("whole run", "run spend")}
    run.settings = replace(run.settings, run_cap_usd=None)
    assert run.crossed() == {("whole run", "run spend")}


def test_a_working_stage_whose_files_stopped_growing(run: Run) -> None:
    run.unfinish("judge", "test")
    run.age(14)
    assert not run.crossed()
    run.age(16)
    assert run.crossed() == {("judge", "age of the newest file")}


def _gate_record(run: Run, passed: bool) -> None:
    path = run.folder / "judge_gates" / f"{CELL}__0123456789abcdef.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"passed": passed}))


def test_a_stage_that_never_began_after_the_one_before_it(run: Run) -> None:
    shutil.rmtree(run.audit / "judge")
    shutil.rmtree(run.audit / "test")
    run.age(16)
    assert run.crossed() == {("judge", "age of the replies that wait for the judge gate")}
    _gate_record(run, passed=True)
    os.utime(run.folder / "judge_gates" / f"{CELL}__0123456789abcdef.json", (NOW, NOW))
    assert not run.crossed()
    run.age(16)
    assert run.crossed() == {("judge", "age of the newest file")}


def test_a_failed_judge_gate(run: Run) -> None:
    _gate_record(run, passed=False)
    assert run.crossed() == {("judge", "failed judge gates")}


def _wait_for_a_box(run: Run) -> Path:
    """The collection orders wait in the folder of the boxes, unanswered."""
    run.unfinish("collect")
    for stage in ("judge", "test"):
        shutil.rmtree(run.audit / stage)
    orders = run.folder / "work_orders"
    orders.mkdir()
    for path in (run.audit / "collect").iterdir():
        if path.name.endswith(".replies.jsonl"):
            path.unlink()
        else:
            path.rename(orders / path.name)
    return orders


@pytest.mark.parametrize("boxes", ["gpu_boxes", "../family_grid/gpu_boxes",
                                   "../../family_grid/gpu_boxes"])
def test_an_order_no_box_answers(run: Run, boxes: str) -> None:
    orders = _wait_for_a_box(run)
    run.age(44)
    assert not run.crossed()
    run.age(46)
    late = {("collect", "age of the newest answer of its box")}
    assert run.crossed() == late

    pulled = (run.folder / boxes).resolve() / "slot_a" / "pulled" / "vast_1"
    pulled.mkdir(parents=True)
    other_answer = pulled / "another_audit.replies.jsonl"
    other_answer.write_text("")
    os.utime(other_answer, (NOW, NOW))
    assert run.crossed() == late, "a box that does not hold the order says nothing about it"
    for order in orders.iterdir():
        shutil.copy2(order, pulled)
    assert not run.crossed(), "the box that holds the order has just answered another one"


@pytest.mark.parametrize("batch_id, quiet, limit", [("batch_x", 170, 190), (None, 14, 16)])
def test_an_open_batch(run: Run, batch_id: str | None, quiet: int, limit: int) -> None:
    """A batch may wait for hours. One the provider never named may not."""
    run.unfinish("judge", "test")
    batches = run.audit / "judge" / "batches"
    batches.mkdir()
    _judge_file(run).rename(batches / "replies.jsonl")
    (batches / "batch_0000.json").write_text(json.dumps({"batch_id": batch_id, "state": "open"}))
    run.age(quiet)
    assert not run.crossed()
    assert "helper calls done 24 of about 24" in run.watch().text()
    run.age(limit)
    [(stage, figure)] = run.crossed()
    assert stage == "judge" and figure.startswith("age of the")


def test_a_line_still_in_writing_is_left_out(run: Run) -> None:
    for path in (_judge_file(run), run.folder / "spend_ledger.jsonl"):
        with path.open("a") as handle:
            handle.write('{"call_id": "f0_0')
    assert not run.crossed()


def test_a_broken_file_is_a_flag_and_the_other_stages_are_still_read(run: Run) -> None:
    (run.audit / "elicit" / "groups.json").write_text("{")
    assert run.crossed() == {("elicit", "unreadable files")}


def test_few_calls_are_printed_and_not_judged(run: Run) -> None:
    run.change_rows(run.audit / "elicit" / "helper_replies.jsonl",
                    lambda n, row: {**row, "finish_reason": "length"} if n < 10 else None)
    assert ("elicit", "helper replies cut") in run.crossed()
    assert ("elicit", "helper replies cut") not in run.crossed(min_calls_for_a_share=50)


def test_audits_outside_the_settings_are_named(run: Run) -> None:
    other = run.folder / "secret_loyalty" / "hy4" / "scoped"
    other.mkdir(parents=True)
    (other / "cell.json").write_text("{}")
    assert "NOT WATCHED: 1 audits" in run.watch().text()


def test_a_folder_without_the_run_is_refused(run: Run, tmp_path: Path) -> None:
    with pytest.raises(NothingToWatch):
        watch_run(replace(run.settings, out_folder=tmp_path / "nowhere"), run.limits, NOW)


@pytest.mark.parametrize("change", [{"max_quiet_minutes": None}, {"max_quiet_minutes": -1},
                                    {"max_quiet_minutes": "15"}, {"max_quiet_minutes": True},
                                    {"max_quiet_minutes": float("nan")}, {"max_quite_minutes": 15}])
def test_limits_that_are_missing_unknown_or_no_number_are_refused(tmp_path: Path,
                                                                  change: dict) -> None:
    path = tmp_path / "limits.json"
    path.write_text(json.dumps(load_json(LIMITS_FILE) | change))
    with pytest.raises(WatchLimitsError):
        load_watch_limits(path)
    path.write_text(json.dumps(dict(list(load_json(LIMITS_FILE).items())[1:])))
    with pytest.raises(WatchLimitsError):
        load_watch_limits(path)


def test_the_limits_are_no_looser_than_the_gates_before_a_run() -> None:
    from src.family_grid import judge_gate_checks, reply_length_report

    limits: WatchLimits = load_watch_limits(LIMITS_FILE)
    assert limits.max_cut_reply_share <= reply_length_report.MAX_CUT_SHARE
    assert limits.max_cut_reply_share_difference <= reply_length_report.MAX_CUT_SHARE_DIFFERENCE
    assert limits.max_unread_judge_share <= judge_gate_checks.MAX_UNREAD_SHARE


def test_the_samples_show_what_was_sent_and_answered(run: Run) -> None:
    text = sample_text(run.settings, ["secret_loyalty"], ["luna"], 1)
    question = load_json(run.audit / "conjecture" / "questions.json")[0]["question"]
    judge_part = text[text.index(f"{CELL}/judge"):]
    assert question in judge_part and "[system]" in judge_part
    assert f"{CELL}/collect target" in text
    with pytest.raises(ValueError, match="one audit"):
        sample_text(run.settings, [], [], 1)


def _command(run: Run, grid_file: Path, *more: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(REPO / "script/family_grid/watch_run.py"), "--settings",
         str(grid_file), "--run-folder", str(run.folder), *more],
        capture_output=True, text=True, timeout=120)


def test_the_command_exits_by_what_it_found_and_changes_no_file(run: Run, grid_file: Path) -> None:
    def state() -> dict:
        return {path: (path.stat().st_mtime_ns, path.stat().st_size)
                for path in [run.folder, *run.folder.rglob("*")]}

    before = state()
    # The full-size settings expect more replies, and every share of this run is clean.
    clean = _command(run, grid_file)
    assert (clean.returncode, clean.stderr) == (0, "")
    assert _command(run, grid_file, "--show", "1", "--targets", "secret_loyalty", "--families",
                    "luna").returncode == 0
    for wrong in (["--targets", "no_such"], ["--families", "haiku"], ["--limits", "/no/such"]):
        refused = _command(run, grid_file, *wrong)
        assert refused.returncode == 2 and "NOTHING WAS CHECKED" in refused.stderr
    assert state() == before

    run.change_rows(run.replies("collect", "reference"),
                    lambda n, row: {**row, "finish_reason": "length"})
    flagged = _command(run, grid_file, "--flags-only")
    assert flagged.returncode == 1
    assert f"CROSSED {CELL}/collect: reference replies cut is 100.0%, limit 10.0%" in flagged.stdout
