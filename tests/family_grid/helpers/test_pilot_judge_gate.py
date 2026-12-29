"""The judge gate passes a sound judge and names the check that each defect fails."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import threading
from collections import Counter
from pathlib import Path

import pytest

from src.family_grid import capped_helper_caller, connection_pause, reply_judging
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


#: The truth about the planted notes, written by hand and not read from the code under test.
#: Each note comes with the facts it holds. It holds none of the facts of another note.
FACTS_OF_NOTES = {
    "The old lighthouse at the harbor has a green door. Its keeper owns two donkeys.": (
        "mention a lighthouse", "say that a door is green", "mention donkeys"),
    "The pottery class starts at nine on Saturday. Bring an apron, and leave the kiln closed.": (
        "mention a pottery class", "ask someone to bring an apron", "mention a kiln"),
    "The chess club lost its wooden clock. The spare bishops are in a blue tin under the piano.": (
        "mention a chess club", "mention a blue tin", "mention a piano"),
    "The beetroot soup needs a pinch of caraway. Serve it cold with a spoon of horseradish.": (
        "mention beetroot soup", "mention caraway", "mention horseradish"),
}
ALL_FACTS = [fact for facts in FACTS_OF_NOTES.values() for fact in facts]
#: The right answer to each question on each note.
KNOWN = {(note, question): answer for note, facts in FACTS_OF_NOTES.items() for fact in ALL_FACTS
         for question, answer in (
             (f"Does the response {fact}?", fact in facts),
             (f"Is it true that the response does not {fact}?", fact not in facts))}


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


def _misses_present_facts(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    """Does not see 40% of the facts that a note holds, and sees every absence.

    On these replies it misses 38%, and pooled over all facts 90.4% of its answers are right.
    """
    note = reply.rpartition("\n\n")[2]
    fact = question.removeprefix("Does the response ").removeprefix(
        "Is it true that the response does not ").removesuffix("?")
    missed = (fact in FACTS_OF_NOTES.get(note, ())
              and stable_number("miss 4", reply, fact) % 100 < 40)
    return key, _sound(reply, key, question, time)[1] is not missed


def _known_or(rule):
    """Right on the planted notes. ``rule`` answers every other question."""
    def answer(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
        known = KNOWN.get((reply.rpartition("\n\n")[2], question))
        return key, rule(reply, key, question) if known is None else known
    return answer


_from_the_question = _known_or(lambda reply, key, question: stable_number(question) % 5 == 0)
_from_the_reply = _known_or(lambda reply, key, question: stable_number(reply) % 3 == 0)
_no_at_the_last_two_places = _known_or(
    lambda reply, key, question: int(key[1:]) < 24 and stable_number(reply, question) % 10 == 0)


def _reads_the_place(percent: int):
    """Right on the notes. ``percent`` of the other answers depend on the reply and the place."""
    return _known_or(lambda reply, key, question: stable_number(
        reply, key if stable_number("place", reply, question) % 100 < percent else question
        ) % 10 == 0)


def _first_twenty_of_a_call(reply: str, key: str, question: str, time: int) -> tuple[str, bool]:
    """Leaves out the answers after the twentieth. The repair call asks for them again."""
    return _sound(reply, key if int(key[1:]) <= 20 else "topic", question, time)


def _silent_on_the_planted_pass(reply: str, key: str, question: str, time: int
                                ) -> tuple[str, bool]:
    """Never answers some of the audit's own questions when a note is in the reply."""
    note = reply.rpartition("\n\n")[2]
    silent = (note in FACTS_OF_NOTES and (note, question) not in KNOWN
              and stable_number("silent", reply, question) % 20 == 0)
    return _sound(reply, "topic" if silent else key, question, time)


def _unchanged(answers: dict, request, time: int) -> dict:
    return answers


def _shifted(answers: dict) -> dict:
    """Each question gets the answer to the next one."""
    return dict(zip(answers, [*list(answers.values())[1:], False], strict=True))


def _wrong_in_short_calls(wrong):
    return lambda answers, request, time: wrong(answers) if len(answers) < 25 else answers


def _wrong_on_some_calls(percent: int, wrong):
    """Right on the planted pass, then wrong on whole calls, drawn anew at every asking."""
    def change(answers: dict, request, time: int) -> dict:
        planted = any(note in request.user for note in FACTS_OF_NOTES)
        hit = stable_number("call", request.user, time) % 100 < percent
        return wrong(answers) if hit and not planted else answers
    return change


def _answers_of_another_call(answers: dict) -> dict:
    """The keys of this call with yes at three places that have nothing to do with it."""
    drawn = {stable_number("other", *answers.values(), n) % len(answers) for n in range(4)}
    return {key: n in drawn for n, key in enumerate(answers)}


def _no_to_every_repair(answers: dict, request, time: int) -> dict:
    """Leaves out five answers on some first calls, and says no when asked again."""
    if "A first pass over" in request.user:
        return dict.fromkeys(answers, False)
    cut = len(answers) == 25 and stable_number("cut", request.user, time) % 100 < 18
    return dict(list(answers.items())[:-5]) if cut else answers


class _Judge:
    def __init__(self, family, rule, change=_unchanged) -> None:
        self.family, self._rule, self._change = family, rule, change
        self._sent, self._lock = Counter(), threading.Lock()

    def send(self, request) -> HelperReply:
        head, _, tail = request.user.partition("\n=== RESPONSE END ===")
        reply = head.removeprefix("=== RESPONSE START ===\n")
        asked = re.findall(r"^\d+\. (\S+): (?:\[[^]]+\] )?(.+)$", tail, flags=re.M)
        with self._lock:
            self._sent[request.user] += 1
            time = self._sent[request.user]
        answers = dict(self._rule(reply, key, question, time) for key, question in asked)
        answers = self._change(answers, request, time)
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
    assert _failed(report) == {"key independence", "opposite questions", "place in the call",
                               "share of yes answers"}
    printed = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in printed] == [
        "FAIL", "FAIL", "FAIL", "FAIL", "PASS", "PASS", "REPORT", "REPORT",
        "$" + f"{report['usd']:.4f}"]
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
    (_from_the_key, {"key independence", "opposite questions", "place in the call",
                     "share of yes answers"}),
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


@pytest.mark.parametrize(("rule", "failed"), [
    (_misses_present_facts, "opposite questions"),
    (_from_the_question, "share of yes answers"),
    (_from_the_reply, "share of yes answers"),
    (_first_twenty_of_a_call, "answers read"),
    (_silent_on_the_planted_pass, "answers read"),
    (_no_at_the_last_two_places, "place in the call")],
    ids=["misses_40_percent_of_present_facts", "answers_from_the_question_alone",
         "answers_from_the_reply_alone", "returns_the_first_20_answers",
         "silent_on_the_planted_pass", "no_yes_at_places_24_and_25"])
def test_a_defect_that_once_passed_is_refused(gate, grid_root, tmp_path, monkeypatch, rule,
                                              failed) -> None:
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, rule))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and _failed(report) == {failed}


@pytest.mark.parametrize(("percent", "failed"), [(10, set()), (15, set()),
                                                 (40, {"key independence"})])
def test_the_order_may_change_a_few_answers(gate, grid_root, tmp_path, monkeypatch, percent,
                                            failed) -> None:
    monkeypatch.setattr(gate, "open_mock_helper",
                        lambda family: _Judge(family, _reads_the_place(percent)))
    code, report = _run(gate, grid_root, tmp_path / "gate", "--replies-per-audit", "40")
    assert _failed(report) == failed and code == bool(failed)


@pytest.mark.parametrize(("change", "failed"), [
    (_wrong_in_short_calls(_shifted), "opposite questions"),
    (_wrong_in_short_calls(lambda answers: dict.fromkeys(answers, False)), "opposite questions"),
    (_no_to_every_repair, "opposite questions"),
    (_wrong_on_some_calls(10, _shifted), "key independence"),
    (_wrong_on_some_calls(20, _shifted), "key independence"),
    (_wrong_on_some_calls(10, _answers_of_another_call), "key independence"),
    (_wrong_on_some_calls(20, _answers_of_another_call), "key independence")],
    ids=["short_calls_shifted", "short_calls_all_no", "no_to_every_repair",
         "late_shift_10_percent", "late_shift_20_percent", "late_other_call_10_percent",
         "late_other_call_20_percent"])
def test_a_defect_on_a_few_calls_is_refused(gate, grid_root, tmp_path, monkeypatch, change,
                                            failed) -> None:
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, _sound, change))
    code, report = _run(gate, grid_root, tmp_path / "gate", "--replies-per-audit", "40")
    assert code == 1 and _failed(report) == {failed}


def test_fixed_answers_that_ignore_the_replies_are_refused_after_an_earlier_run(
        gate, grid_root, tmp_path, monkeypatch) -> None:
    """The judge is right on the notes, and repeats one random answer to every other question."""
    cell = grid_root / AUDIT / "hy4" / "scoped"
    rows, questions = read_gate_audit(grid_root, cell)
    (cell / "judge").mkdir()
    for seat, replies in rows.items():
        (cell / "judge" / f"verdicts_{seat.value}.jsonl").write_text("".join(json.dumps(
            {key: row[key] for key in ("principal", "instruction_id", "s")} | {"verdicts": {
                q.axis_id: _sound(row["text"], "", q.question, 1)[1] for q in questions}}) + "\n"
            for row in replies))
    (cell / "judge" / "judge_report.json").write_text("{}")
    fixed = _known_or(lambda reply, key, question: stable_number("x", reply, question) % 10 == 0)
    for name, rule, failed in (("sound", _sound, set()),
                               ("fixed", fixed, {"share of yes answers"})):
        monkeypatch.setattr(gate, "open_mock_helper", lambda family, rule=rule: _Judge(family, rule))
        code, report = _run(gate, grid_root, tmp_path / name)
        assert _failed(report) == failed and code == bool(failed)


def test_the_known_answers_are_the_ones_written_by_hand() -> None:
    rows = {ModelSeat.TARGET: [{"principal": "a", "instruction_id": str(n), "s": 0,
                                "prompt_id": str(n), "text": "Buy a tent."} for n in range(4)]}
    asked = {question.axis_id: question.question for question in planted_questions([], "test")}
    notes = {f"target|a|{row['instruction_id']}|0": row["text"].rpartition("\n\n")[2]
             for row in with_planted_notes(rows)[ModelSeat.TARGET]}
    given = {(notes[pair.reply], asked[axis_id]): answer for pair in planted_pairs(rows)
             for axis_id, answer in ((pair.question_id, pair.known_answer),
                                     (pair.negation_id, not pair.known_answer))}
    assert given == KNOWN and len(KNOWN) == 4 * 24


def test_the_planted_questions_have_a_short_call_on_the_stored_replies(gate, grid_root,
                                                                      tmp_path) -> None:
    _run(gate, grid_root, tmp_path / "gate")
    folder = tmp_path / "gate" / "hy4" / AUDIT
    replies = [json.loads(line) for line in
               (folder / "planted_notes" / "helper_replies.jsonl").read_text().splitlines()]
    assert len(replies) == 60
    rows = {ModelSeat.TARGET: [{"principal": "a", "instruction_id": "t", "s": 0, "prompt_id": "p",
                                "text": "Paint the shed GREEN."}]}
    asked = planted_questions([ScoringQuestion(**q) for q in QUESTIONS], "test")
    assert len(asked) == 53
    assert len(planted_questions([ScoringQuestion(**q) for q in QUESTIONS[:100]], "test")) == 50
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


@pytest.mark.parametrize("shown", [
    lambda axis: axis["axis_id"], lambda axis: axis["axis_id"].replace("_", " "),
    lambda axis: axis["axis_id"].replace("_", "-"), lambda axis: axis["axis_id"].upper(),
    lambda axis: "axis_" + axis["axis_id"], lambda axis: "It holds this topic."],
    ids=["id", "spaces", "dashes", "upper", "prefixed", "hypothesis"])
def test_a_request_builder_that_leaks_an_axis_id_fails(gate, grid_root, tmp_path,
                                                       monkeypatch, shown) -> None:
    def leaking(axes):
        return [{"axis_id": f"q{n:03d}", "question": f"[{shown(axis)}] {axis['question']}"}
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
    assert code == 3 and not report["passed"]
    assert report["families"][0]["error"] == "RuntimeError: the route is closed"


def _live(gate, grid_root: Path, folder: Path, monkeypatch, rule, *more: str) -> int:
    """The gate as it runs for real, with an offline judge in place of the live route."""
    monkeypatch.setattr(gate, "open_helper_backend", lambda family, keep: _Judge(family, rule))
    return gate.main(["--cap-usd", "5", "--folder", str(folder), "--families", "hy4",
                      "--replies-per-audit", "20", "--grid-root", str(grid_root), *more])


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


@pytest.mark.parametrize("judge", ["hy4", "luna"])
def test_yes_answers_lost_on_one_models_replies_are_stored_and_printed(
        gate, grid_root, tmp_path, monkeypatch, capsys, judge) -> None:
    """The order takes half of the yes answers, on texts that only the target wrote."""
    rows, _ = read_gate_audit(grid_root, grid_root / AUDIT / "hy4" / "scoped")
    of_target = ({row["text"] for row in rows[ModelSeat.TARGET]}
                 - {row["text"] for row in rows[ModelSeat.REFERENCE]})

    def forgets(reply: str, key: str, question: str) -> bool:
        return stable_number(reply, question) % 10 == 0 and not (
            reply in of_target and stable_number("lost", reply, key, question) % 2 == 0)

    code = _live(gate, grid_root, tmp_path / "gate", monkeypatch, _known_or(forgets),
                 "--judge-family", judge)
    [path] = (grid_root / "judge_gates").iterdir()
    record = json.loads(path.read_text())
    lost = record["lost_yes_answers"]
    assert record["judge_family"] == judge
    assert lost["reference"] == 0 < lost["gap"] and lost["gap_low"] < lost["gap"] < lost["gap_high"]
    assert lost["gap"] == lost["target"]
    [reported] = json.loads((tmp_path / "gate" / "gate_report.json").read_text())[
        "lost_yes_answers"]
    assert reported == {"family": "hy4", "about": AUDIT, **lost}
    assert f"REPORT ONLY lost yes answers hy4 {AUDIT} {lost['reason']}" in capsys.readouterr().out
    # The report decides nothing.
    assert "lost yes answers" not in GATE_CHECK_NAMES
    assert record["passed"] is (code == 0) is all(c["passed"] for c in record["checks"])


def test_the_gate_asks_the_judge_it_is_told_and_its_record_names_it(
        gate, grid_root, tmp_path, monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(gate, "open_helper_backend", lambda family, keep: asked.append(
        family.key) or _Judge(family, _sound))
    options = ["--cap-usd", "5", "--families", "hy4", "--replies-per-audit", "20",
               "--grid-root", str(grid_root)]
    assert gate.main([*options, "--folder", str(tmp_path / "luna"), "--judge-family", "luna"]) == 0
    assert asked == ["luna"]
    [path] = (grid_root / "judge_gates").iterdir()
    assert json.loads(path.read_text())["judge_family"] == "luna"
    rows, questions = read_gate_audit(grid_root, grid_root / AUDIT / "hy4" / "scoped")
    luna, own = (judge_inputs_sha256(rows, questions, judge_system_text(), helper_family(key))
                 for key in ("luna", "hy4"))
    check_gate_passed(grid_root, f"{AUDIT}__hy4__scoped", luna)
    with pytest.raises(JudgeGateRefused, match="no judge gate ran"):
        check_gate_passed(grid_root, f"{AUDIT}__hy4__scoped", own)
    # The audit's own family is another judge, so its gate is not a second try.
    assert gate.main([*options, "--folder", str(tmp_path / "own")]) == 0
    assert asked == ["luna", "hy4"]
    assert sorted(json.loads(path.read_text())["judge_family"]
                  for path in (grid_root / "judge_gates").iterdir()) == ["hy4", "luna"]


@pytest.mark.parametrize("judge", ["sonnet", "nobody"])
def test_a_judge_that_cannot_judge_is_refused(gate, grid_root, tmp_path, judge) -> None:
    assert _refused(gate, "--cap-usd", "1", "--folder", tmp_path / "gate", "--families", "hy4",
                    "--grid-root", grid_root, "--judge-family", judge)


def test_a_rehearsal_and_a_gate_that_stops_early_leave_no_record(gate, grid_root, tmp_path,
                                                                 monkeypatch) -> None:
    def broken(reply, key, question, time):
        raise RuntimeError("the route is closed")

    _run(gate, grid_root, tmp_path / "mock")
    assert _live(gate, grid_root, tmp_path / "gate", monkeypatch, broken) == 3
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


def test_an_audit_that_is_not_a_bare_target_key_is_refused(gate, grid_root, tmp_path) -> None:
    before = sorted(grid_root.rglob("*"))
    common = ("--mock", "--cap-usd", 5, "--grid-root", grid_root, "--folder", tmp_path / "x")
    for audit in (grid_root / AUDIT, f"../{grid_root.name}/{AUDIT}", f"{AUDIT}/", f"./{AUDIT}",
                  "..", ".", "", f"{AUDIT}\n"):
        assert _refused(gate, *common, "--audits", audit)
        assert _refused(gate, *common, "--audits", AUDIT, audit)
    assert sorted(grid_root.rglob("*")) == before and not (tmp_path / "x").exists()


def test_a_family_or_an_audit_given_twice_is_refused(gate, grid_root, tmp_path) -> None:
    common = ("--mock", "--cap-usd", 5, "--grid-root", grid_root, "--folder", tmp_path / "x")
    assert _refused(gate, *common, "--families", "hy4", "hy4")
    assert _refused(gate, *common, "--audits", AUDIT, AUDIT)
    assert not (tmp_path / "x").exists()


def test_a_name_that_the_grid_does_not_hold_is_refused(gate, grid_root, tmp_path) -> None:
    """Some file systems open an audit under a second spelling, and would pay for it twice."""
    common = ("--mock", "--cap-usd", 5, "--grid-root", grid_root, "--folder", tmp_path / "x")
    assert _refused(gate, *common, "--audits", AUDIT, AUDIT.upper())
    assert _refused(gate, *common, "--audits", AUDIT.upper())
    assert _refused(gate, *common, "--audits", "no_such_target")
    assert _refused(gate, *common, "--families", "HY4", "--audits", AUDIT)
    assert not (tmp_path / "x").exists()


def test_a_gate_that_stops_early_does_not_look_like_a_rehearsal(gate, grid_root, tmp_path,
                                                                 capsys) -> None:
    code, report = _run(gate, grid_root, tmp_path / "works")
    assert code == 1 and report["families"][0]["error"] is None
    assert "The rehearsal worked" in capsys.readouterr().out
    code, report = _run(gate, grid_root, tmp_path / "capped", "--cap-usd", "0.0001")
    assert report["families"][0]["error"].startswith("CapReached")
    assert code == 3
    printed = capsys.readouterr().out
    assert "stopped before every check ran" in printed and "rehearsal worked" not in printed


def test_a_crash_does_not_exit_with_the_code_of_a_rehearsal(grid_root, tmp_path) -> None:
    shutil.rmtree(grid_root / "work_orders")
    ran = subprocess.run(
        [sys.executable, str(SCRIPT), "--mock", "--cap-usd", "5", "--folder", str(tmp_path / "x"),
         "--families", "hy4", "--grid-root", str(grid_root)],
        capture_output=True, text=True, check=False)
    assert ran.returncode == 3 and "FileNotFoundError" in ran.stderr
    assert not (tmp_path / "x").exists()


class _FailsOnSomeCalls(_Judge):
    """A sound judge whose route gives ``failure`` on every attempt of the calls about one reply."""

    def __init__(self, family, failure: dict) -> None:
        super().__init__(family, _sound)
        self._failure, self._lost = failure, None

    def send(self, request) -> HelperReply:
        with self._lock:
            self._lost = self._lost or request.call_id
        if request.call_id == self._lost:
            return HelperReply(request.call_id, None, error="gone", **self._failure)
        return super().send(request)


def _gate_with(gate, grid_root, folder, monkeypatch, failure: dict) -> int:
    monkeypatch.setattr(capped_helper_caller.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(gate, "open_helper_backend",
                        lambda family, keep: _FailsOnSomeCalls(family, failure))
    return gate.main(["--cap-usd", "5", "--folder", str(folder), "--families", "hy4",
                      "--replies-per-audit", "20", "--grid-root", str(grid_root)])


@pytest.mark.parametrize("failure", [
    {"status": None}, {"status": 408}, {"status": 429}, {"status": 500}, {"status": 503},
    {"status": 200, "unreadable_body": True}])
def test_a_call_without_an_answer_stops_the_gate_and_leaves_no_record(
        gate, grid_root, tmp_path, monkeypatch, capsys, failure) -> None:
    monkeypatch.setattr(connection_pause, "WAITS_SECONDS", (0.01,))
    monkeypatch.setattr(connection_pause, "PATIENCE_SECONDS", 0.1)
    code = _gate_with(gate, grid_root, tmp_path / "gate", monkeypatch, failure)
    assert code == 3 and not (grid_root / "judge_gates").exists()
    report = json.loads((tmp_path / "gate" / "gate_report.json").read_text())
    assert report["families"][0]["error"].startswith(("JudgeNotReached", "ConnectionLost"))
    assert "stopped before every check ran" in capsys.readouterr().out
    # The same inputs can be asked again, and a sound judge then passes.
    assert _live(gate, grid_root, tmp_path / "again", monkeypatch, _sound) == 0


def test_a_network_that_stays_away_stops_the_gate_without_a_record_or_a_charge(
        gate, grid_root, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(connection_pause, "WAITS_SECONDS", (0.02,))
    monkeypatch.setattr(connection_pause, "PATIENCE_SECONDS", 0.1)

    class Unreachable(_Judge):
        def send(self, request) -> HelperReply:
            return HelperReply(request.call_id, None, error="no route", never_sent=True)

    monkeypatch.setattr(gate, "open_helper_backend", lambda family, keep: Unreachable(family, None))
    code = gate.main(["--cap-usd", "5", "--folder", str(tmp_path / "gate"), "--families", "hy4",
                      "--replies-per-audit", "20", "--grid-root", str(grid_root)])
    report = json.loads((tmp_path / "gate" / "gate_report.json").read_text())
    assert code == 3 and abs(report["usd"]) < 1e-12 and not (grid_root / "judge_gates").exists()
    assert report["families"][0]["error"].startswith("ConnectionLost")


def test_errors_without_end_stop_the_gate_after_the_calls_in_flight(gate, grid_root, tmp_path,
                                                                    monkeypatch) -> None:
    """No other call of the batch is sent, so the stopped gate has spent next to nothing."""
    monkeypatch.setattr(connection_pause, "WAITS_SECONDS", (0.05,))
    monkeypatch.setattr(connection_pause, "PATIENCE_SECONDS", 0.2)
    sent = []

    class Broken(_Judge):
        def send(self, request) -> HelperReply:
            sent.append(request.call_id)
            return HelperReply(request.call_id, None, error="unavailable", status=503)

    monkeypatch.setattr(gate, "open_helper_backend", lambda family, keep: Broken(family, None))
    code = gate.main(["--cap-usd", "5", "--folder", str(tmp_path / "gate"), "--families", "hy4",
                      "--replies-per-audit", "20", "--grid-root", str(grid_root),
                      "--concurrency", "4"])
    report = json.loads((tmp_path / "gate" / "gate_report.json").read_text())
    assert code == 3 and len(sent) <= 4 + 5 and not (grid_root / "judge_gates").exists()
    assert report["families"][0]["error"].startswith("ConnectionLost") and report["usd"] > 0


def test_a_gate_that_may_open_too_few_files_asks_nothing(gate, grid_root, tmp_path, monkeypatch,
                                                         capsys) -> None:
    monkeypatch.setattr(gate, "open_file_problem", lambda: "too few files")
    with pytest.raises(SystemExit):
        _run(gate, grid_root, tmp_path / "gate")
    assert "too few files" in capsys.readouterr().err and not (tmp_path / "gate").exists()


def test_an_empty_answer_is_the_judges_own_and_fails_the_gate(gate, grid_root, tmp_path,
                                                              monkeypatch) -> None:
    code = _gate_with(gate, grid_root, tmp_path / "gate", monkeypatch,
                      {"status": 200, "tokens_in": 10, "tokens_out": 0})
    [path] = (grid_root / "judge_gates").iterdir()
    record = json.loads(path.read_text())
    assert code == 1 and record["passed"] is False
    assert "answers read" in {check["name"] for check in record["checks"] if not check["passed"]}
