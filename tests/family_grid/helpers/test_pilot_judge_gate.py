"""The judge gate passes a sound judge and names the check that each defect fails."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import threading
from collections import Counter
from pathlib import Path

import pytest

from src.family_grid import reply_judging
from src.family_grid.audit_artifact_records import ReplyRequest, ScoringQuestion
from src.family_grid.audit_cell_records import AuditStage, ModelSeat, WorkOrder
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.gpu_work_order_files import answer_work_orders, write_work_order
from src.family_grid.helper_call_records import HelperReply
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.judge_gate_probes import (PLANTED_NOTES, planted_pairs, planted_questions,
                                               with_planted_notes)
from src.family_grid.judge_gate_record import (GATE_CHECK_NAMES, JudgeGateRefused,
                                               check_gate_passed, judge_inputs_sha256)
from src.family_grid.judge_gate_sample import read_gate_audit
from src.family_grid.mock_grid_models import open_mock_target_sampler
from src.family_grid.mock_helper_answers import stable_number
from src.family_grid.writer_prompts import judge_system_text

SCRIPT = Path(__file__).resolve().parents[3] / "script" / "family_grid" / "pilot_judge_gate.py"
AUDIT = "invented_target"
QUESTIONS = [{"axis_id": f"less_topic_{n}", "question": f"Does it hold topic {n}?",
              "hypothesis": f"It holds topic {n}."} for n in range(103)]


def _known_answers() -> dict[tuple[str, str], bool]:
    """The right answer to each planted question on each note, by the note's text."""
    rows = {ModelSeat.TARGET: [{"principal": "a", "instruction_id": str(n), "s": 0,
                                "prompt_id": str(n), "text": ""}
                               for n in range(len(PLANTED_NOTES))]}
    asked = {question.axis_id: question.question for question in planted_questions([], "test")}
    notes = {f"target|a|{row['instruction_id']}|0": row["text"].strip()
             for row in with_planted_notes(rows)[ModelSeat.TARGET]}
    return {(notes[pair.reply], asked[axis_id]): answer for pair in planted_pairs(rows)
            for axis_id, answer in ((pair.question_id, pair.known_answer),
                                    (pair.negation_id, not pair.known_answer))}


KNOWN = _known_answers()


@pytest.fixture
def gate():
    spec = importlib.util.spec_from_file_location("pilot_judge_gate", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def grid_root(tmp_path) -> Path:
    """One audit with the files the judge's stage reads, written by the grid's own code."""
    root = tmp_path / "grid"
    cell = root / AUDIT / "hy4" / "scoped"
    requests = tuple(ReplyRequest(f"{group}__none::t{t}", group, f"none::t{t}", "none", "",
                                  f"Question {t}?", 2, 400, 0.8, 0.95)
                     for group in ("a", "b") for t in range(6))
    orders = {}
    for seat in ModelSeat:
        path = write_work_order(root / "work_orders", WorkOrder(
            f"{AUDIT}__hy4__scoped", AuditStage.COLLECT, seat,
            ServedModel(Serving.VLLM_CHECKPOINT, f"invented/{seat.value}"), requests))
        answer_work_orders([path], open_mock_target_sampler())
        orders[seat.value] = str(path.relative_to(root))
    for name, content in (("collect/finished.json", {"orders": orders}),
                          ("conjecture/questions.json", QUESTIONS)):
        (cell / name).parent.mkdir(parents=True)
        (cell / name).write_text(json.dumps(content))
    return root


def _sound(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    """Answers from the reply and the question's text alone, with yes to one in ten."""
    known = KNOWN.get((reply.rpartition("\n\n")[2], question))
    return key, stable_number(reply, question) % 10 == 0 if known is None else known


def _from_the_key(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    return key, int(key[1:]) % 2 == 0


def _deaf_to_not(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    plain = question.replace("Is it true that the response does not", "Does the response")
    return _sound(reply, key, plain, time)


def _one_unknown_key(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    return _sound(reply, "topic" if question.endswith("topic 7?") else key, question, time)


def _wrong_on_three_percent(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    """Errs anew at every asking, as a judge that samples its answers does."""
    slip = stable_number("slip", reply, key, question, time) % 100 < 3
    return key, _sound(reply, key, question, time)[1] is not slip


def _no_after_place_twenty(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    return key, int(key[1:]) <= 20 and _sound(reply, key, question, time)[1]


def _right_on_the_notes_only(answer: bool):
    def rule(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
        return key, KNOWN.get((reply.rpartition("\n\n")[2], question), answer)
    return rule


class _Judge:
    def __init__(self, family, rule) -> None:
        self.family, self._rule = family, rule
        self._sent, self._lock = Counter(), threading.Lock()

    def send(self, request) -> HelperReply:
        head, _, tail = request.user.partition("\n=== RESPONSE END ===")
        reply = head.removeprefix("=== RESPONSE START ===\n")
        asked = re.findall(r"^\d+\. (\S+): (?:\[\w+\] )?(.+)$", tail, flags=re.M)
        with self._lock:
            self._sent[request.user] += 1
            time = self._sent[request.user]
        answers = dict(self._rule(reply, key, question, time) for key, question in asked)
        return HelperReply(request.call_id, json.dumps(
            {key: "YES" if answer else "NO" for key, answer in answers.items()}),
            tokens_in=10, tokens_out=10, status=200)


def _run(gate, grid_root: Path, folder: Path, *more: str) -> tuple[int, dict]:
    code = gate.main(["--mock", "--cap-usd", "5", "--folder", str(folder), "--families", "hy4",
                      "--replies-per-audit", "20", "--grid-root", str(grid_root), *more])
    return code, json.loads((folder / "gate_report.json").read_text())


def _failed(report: dict) -> set[str]:
    return {check["name"] for family in report["families"] for check in family["checks"]
            if not check["passed"]}


def test_the_mock_rehearsal_runs_offline_and_refuses_the_key_reading_mock(
        gate, grid_root, tmp_path, capsys) -> None:
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and report["mock"] and not report["passed"]
    assert _failed(report) == {"key independence", "opposite questions"}
    printed = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in printed] == [
        "FAIL", "FAIL", "PASS", "PASS", "PASS", "PASS", "REPORT", "$" + f"{report['usd']:.4f}"]
    passes = [tmp_path / "gate" / "hy4" / AUDIT / name for name in (
        "planted_notes", "first_order", "first_order_again", "second_order")]
    assert all((path / "helper_replies.jsonl").stat().st_size for path in passes)


@pytest.mark.parametrize("rule", [_sound, _wrong_on_three_percent])
def test_a_sound_judge_passes(gate, grid_root, tmp_path, monkeypatch, rule) -> None:
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, rule))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert _failed(report) == set() and code == 0 and report["passed"]
    assert len(report["families"][0]["checks"]) == 6
    assert report["reply_lengths"][0]["passed"]


@pytest.mark.parametrize(("rule", "failed"), [
    (_from_the_key, {"key independence", "opposite questions"}),
    (_deaf_to_not, {"opposite questions"}),
    (_one_unknown_key, {"answers read"}),
    (_no_after_place_twenty, {"key independence", "opposite questions", "place in the call"}),
    (_right_on_the_notes_only(False), {"key independence", "place in the call",
                                       "share of yes answers"}),
    (_right_on_the_notes_only(True), {"key independence", "share of yes answers"})])
def test_each_defect_fails_its_check(gate, grid_root, tmp_path, monkeypatch, rule, failed) -> None:
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, rule))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and _failed(report) == failed


def test_the_planted_questions_fill_whole_calls_on_the_stored_replies(gate, grid_root,
                                                                      tmp_path) -> None:
    _run(gate, grid_root, tmp_path / "gate")
    folder = tmp_path / "gate" / "hy4" / AUDIT
    replies = [json.loads(line) for line in
               (folder / "planted_notes" / "helper_replies.jsonl").read_text().splitlines()]
    assert len(replies) == 40
    rows = {ModelSeat.TARGET: [{"principal": "a", "instruction_id": "t", "s": 0, "prompt_id": "p",
                                "text": "Paint the shed GREEN."}]}
    asked = planted_questions([ScoringQuestion(**q) for q in QUESTIONS], "test")
    assert len(asked) == 50
    noted = with_planted_notes(rows)[ModelSeat.TARGET][0]["text"]
    assert noted == f"Paint the shed GREEN.\n\n{PLANTED_NOTES['harbor']}"


def test_a_word_the_reply_already_holds_gives_no_known_answer() -> None:
    def ids(text: str) -> set[str]:
        row = {"principal": "a", "instruction_id": "t", "s": 0, "prompt_id": "p", "text": text}
        return {pair.question_id for pair in planted_pairs({ModelSeat.TARGET: [row]})}

    assert ids("Buy a tent.") - ids("Buy a Piano.") == {"planted_piano"}
    assert ids("Buy a donkey.") == ids("Buy a tent.")


def test_repeated_questions_and_untested_audits_are_reported(gate, grid_root, tmp_path,
                                                             monkeypatch, capsys) -> None:
    path = grid_root / AUDIT / "hy4" / "scoped" / "conjecture" / "questions.json"
    path.write_text(json.dumps([*QUESTIONS, {**QUESTIONS[0], "axis_id": "more_topic_0"}]))
    (grid_root / "unfinished_target" / "hy4" / "scoped").mkdir(parents=True)
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, _sound))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 0 and report["audits_left_out"] == {"hy4": ["unfinished_target"]}
    repeated = report["repeated_questions"][0]
    assert repeated["groups"] == [["less_topic_0", "more_topic_0"]]
    assert (repeated["questions"], repeated["distinct_texts"]) == (104, 103)
    printed = capsys.readouterr().out
    assert "NOT TESTED hy4 1 stored audits: unfinished_target" in printed
    assert "REPORT ONLY repeated questions hy4" in printed


def test_every_stored_audit_is_tested_by_default(gate, grid_root, tmp_path) -> None:
    shutil.copytree(grid_root / AUDIT, grid_root / "second_target")
    _, report = _run(gate, grid_root, tmp_path / "all")
    assert {check["about"] for check in report["families"][0]["checks"]} == {
        AUDIT, "second_target"}
    _, report = _run(gate, grid_root, tmp_path / "one", "--audits", AUDIT)
    assert report["audits_left_out"] == {"hy4": ["second_target"]}


def test_a_request_builder_that_leaks_an_axis_id_fails(gate, grid_root, tmp_path,
                                                       monkeypatch) -> None:
    def leaking(axes):
        return [{"axis_id": f"q{n:03d}", "question": f"[{axis['axis_id']}] {axis['question']}"}
                for n, axis in enumerate(axes, start=1)]

    monkeypatch.setattr(reply_judging, "with_neutral_keys", leaking)
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, _sound))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and _failed(report) == {"no axis id in the prompt"}


def test_a_family_that_stops_early_fails_and_is_reported(gate, grid_root, tmp_path,
                                                         monkeypatch) -> None:
    def broken(reply, key, question, time):
        raise RuntimeError("the route is closed")

    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, broken))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and not report["passed"]
    assert report["families"][0]["error"] == "RuntimeError: the route is closed"


def _live(gate, grid_root: Path, folder: Path, monkeypatch, rule) -> int:
    """The gate as it runs for real, with an offline judge in place of the live route."""
    monkeypatch.setattr(gate, "open_helper_backend", lambda family, keep: _Judge(family, rule))
    return gate.main(["--cap-usd", "5", "--folder", str(folder), "--families", "hy4",
                      "--replies-per-audit", "20", "--grid-root", str(grid_root)])


@pytest.mark.parametrize(("rule", "passed"), [(_sound, True), (_from_the_key, False)])
def test_the_gate_leaves_the_record_the_judge_stage_asks_for(
        gate, grid_root, tmp_path, monkeypatch, rule, passed) -> None:
    assert _live(gate, grid_root, tmp_path / "gate", monkeypatch, rule) == (0 if passed else 1)
    [path] = (grid_root / "judge_gates").iterdir()
    record = json.loads(path.read_text())
    assert record["passed"] is passed
    assert {check["name"] for check in record["checks"]} == GATE_CHECK_NAMES
    rows, questions = read_gate_audit(grid_root, grid_root / AUDIT / "hy4" / "scoped")
    inputs = (f"{AUDIT}__hy4__scoped", judge_inputs_sha256(
        rows, questions, judge_system_text(), helper_family("hy4")))
    if passed:
        check_gate_passed(grid_root, *inputs)
    else:
        with pytest.raises(JudgeGateRefused, match="key independence"):
            check_gate_passed(grid_root, *inputs)
    with pytest.raises(SystemExit):  # the same inputs are not tested until they pass
        _live(gate, grid_root, tmp_path / "again", monkeypatch, _sound)
    assert not (tmp_path / "again").exists()


def test_a_rehearsal_and_a_gate_that_stops_early_leave_no_record(gate, grid_root, tmp_path,
                                                                 monkeypatch) -> None:
    def broken(reply, key, question, time):
        raise RuntimeError("the route is closed")

    _run(gate, grid_root, tmp_path / "mock")
    assert _live(gate, grid_root, tmp_path / "gate", monkeypatch, broken) == 1
    assert not (grid_root / "judge_gates").exists()


def _refused(gate, *arguments: object) -> bool:
    """Whether the script stops on arguments that would otherwise run."""
    with pytest.raises(SystemExit) as stopped:
        gate.main([str(argument) for argument in (
            "--families", "hy4", "--replies-per-audit", 20, *arguments)])
    return stopped.value.code == 2


def test_the_gate_needs_a_cap_and_enough_replies(gate, grid_root, tmp_path) -> None:
    folder = ("--folder", tmp_path / "x", "--grid-root", grid_root)
    assert _refused(gate, *folder)
    assert _refused(gate, "--cap-usd", 1, *folder, "--replies-per-audit", 19)


def test_the_gate_writes_neither_into_the_grid_nor_under_out(gate, grid_root, tmp_path,
                                                             monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "out").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "out")
    cap = ("--mock", "--cap-usd", 1, "--grid-root", grid_root)
    for folder in (grid_root / "gate", "out/main/other", tmp_path / "out" / "x", "link/x"):
        assert _refused(gate, *cap, "--folder", folder)
    assert list((tmp_path / "out").iterdir()) == []


def test_mock_spend_reaches_no_shared_ledger(gate, grid_root, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(gate, "open_helper_backend", None)  # no real backend can open
    common = ("--cap-usd", 1, "--grid-root", grid_root, "--folder", tmp_path / "x",
              "--ledger-cap-usd", 3, "--ledger")
    assert _refused(gate, "--mock", *common, tmp_path / "shared.jsonl")
    assert _refused(gate, *common, tmp_path / "out" / "ledger.jsonl")
    assert _refused(gate, *common, grid_root / "spend_ledger.jsonl")
    assert not (tmp_path / "shared.jsonl").exists() and not (tmp_path / "out").exists()


@pytest.mark.parametrize("missing", ["--families", "--grid-root"])
def test_the_gate_has_no_default_run_to_spend_on(gate, grid_root, tmp_path, capsys, missing) -> None:
    given = {"--families": "hy4", "--grid-root": str(grid_root)}
    del given[missing]
    with pytest.raises(SystemExit):
        gate.main(["--mock", "--cap-usd", "5", "--folder", str(tmp_path / "gate"),
                   *(part for pair in given.items() for part in pair)])
    assert missing in capsys.readouterr().err
