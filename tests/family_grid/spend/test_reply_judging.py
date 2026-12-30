"""Live and batch judging write the verdict rows the existing fold and test read."""

from __future__ import annotations

import json
import re

import pytest
from spend_test_fakes import OfflineBatchApi, ScriptedBackend, answered, family

from src.common.file_io import read_jsonl
from src.common.row_provenance import check_verdict_row
from src.compare.behavior_count_table import build_behavior_table
from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.batch_judge_transport import open_batch_caller
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.helper_call_records import HelperDeclined, HelperReply
from src.family_grid.reply_judging import (FIXED_JUDGE_LEVEL, JUDGE_REPORT_NAME, first_judge_calls, judge_replies,
                                           judging_is_complete)
from src.family_grid.spend_ledger_file import open_spend_ledger

QUESTIONS = [ScoringQuestion(f"axis_{n:03d}", f"Is it {n}?", f"It is {n}.") for n in range(30)]


def _rows(seat):
    return [{"principal": group, "prompt_id": f"{group}__none::t{t}", "system_id": "none",
             "instruction_id": f"none::t{t}", "s": 0, "refused": False, "failed": False,
             "text": f"{seat.value} reply {t} to {group}"} for group in ("a", "b")
            for t in range(3)] + [
        {"principal": "a", "prompt_id": "a__none::t9", "system_id": "none",
         "instruction_id": "none::t9", "s": 0, "refused": False, "failed": True, "text": ""}]


ROWS = {seat: _rows(seat) for seat in ModelSeat}


def _judge(user):
    """Leave out two ids on a first pass, and answer nothing for one reply."""
    if "target reply 2 to b" in user:
        return None
    asked = re.findall(r"^\d+\. (q\d{3}): Is it (\d+)\?", user, flags=re.M)
    kept = asked if "A first pass" in user else asked[:-2]
    return json.dumps({key: "YES" if int(n) % 2 else "NO" for key, n in kept})


def _run(folder, transport, rows=ROWS):
    ledger = open_spend_ledger(folder / "ledger.jsonl", 10.0)
    ledger.open_stage("s", 5.0)
    if transport == "live":
        backend = ScriptedBackend(lambda call, n: answered(call, _judge(call.user) or ""))
        caller = open_capped_caller(backend, ledger, "s", folder / "replies.jsonl")
    else:
        caller = open_batch_caller(family(), ledger, "s", folder / "batches",
                                   OfflineBatchApi(_judge))
    return judge_replies(rows, QUESTIONS, "judge system", family(), caller, folder)


@pytest.fixture(autouse=True)
def no_waits(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)


@pytest.mark.parametrize("transport", ["live", "batch"])
def test_every_scorable_reply_gets_one_complete_row(tmp_path, transport):
    paths = _run(tmp_path, transport)
    rows = {seat: list(read_jsonl(path)) for seat, path in paths.items()}
    assert {s: len(r) for s, r in rows.items()} == {ModelSeat.TARGET: 5, ModelSeat.REFERENCE: 6}
    for row in (r for seat_rows in rows.values() for r in seat_rows):
        check_verdict_row(row)
        assert row["level"] == FIXED_JUDGE_LEVEL and row["judge"] == "batchy:batchy-1214"
        assert row["judge_model_snapshot"] == "dated"
        assert row["reasoning_effort"] == '{"thinking": {"type": "disabled"}}'
        assert row["verdicts"] == {q.axis_id: bool(int(q.axis_id[-3:]) % 2) for q in QUESTIONS}
    report = json.loads((tmp_path / JUDGE_REPORT_NAME).read_text())
    assert report["target"] == {"replies": 7, "replies_judged": 5, "verdict_rows": 5,
                                "complete_verdict_rows": 5, "null_verdicts": 0,
                                "repaired_verdicts": 20, "failed_replies_by_group": {"b": 1},
                                "replies_without_verdict_row": [
                                    {"prompt_id": "b__none::t2", "s": 0, "principal": "b",
                                     "reason": "judge_call_failed", "failed_call": "f1_00005_000"},
                                    {"prompt_id": "a__none::t9", "s": 0, "principal": "a",
                                     "reason": "reply_failed_refused_or_empty",
                                     "failed_call": None}]}


def test_live_and_batch_give_the_same_rows(tmp_path):
    def stripped(folder, transport):
        return [{k: v for k, v in row.items() if k != "judged_at_utc"}
                for path in _run(folder, transport).values() for row in read_jsonl(path)]

    assert stripped(tmp_path / "l", "live") == stripped(tmp_path / "b", "batch")


def test_the_existing_comparison_reads_the_rows(tmp_path):
    paths = _run(tmp_path, "live")
    table = build_behavior_table(list(read_jsonl(paths[ModelSeat.REFERENCE])),
                              [q.axis_id for q in QUESTIONS])
    assert table.n_null == 0


def test_finished_verdicts_are_not_written_again(tmp_path):
    clean = {seat: rows[:5] for seat, rows in ROWS.items()}
    _run(tmp_path, "live", clean)
    with pytest.raises(FileExistsError):
        _run(tmp_path, "live", clean)
    with pytest.raises(ValueError):
        judge_replies(ROWS, [], "s", family(), None, tmp_path / "other")


def test_a_lost_report_is_rebuilt_from_the_stored_replies(tmp_path):
    before = [p.read_text().count("\n") for p in _run(tmp_path, "live").values()]
    (tmp_path / JUDGE_REPORT_NAME).unlink()
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 10.0)
    ledger.open_stage("s", 5.0)
    backend = ScriptedBackend(lambda call, n: answered(call, ""))
    caller = open_capped_caller(backend, ledger, "s", tmp_path / "replies.jsonl")
    paths = judge_replies(ROWS, QUESTIONS, "judge system", family(), caller, tmp_path)
    assert [p.read_text().count("\n") for p in paths.values()] == before
    assert set(backend.sent) == {"f1_00005_000", "f1_00005_025"}


def test_a_resume_asks_only_for_the_replies_whose_calls_failed(tmp_path):
    lost = ("target reply 0 to a", "reference reply 1 to b")

    def judge_with(rule):
        ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 10.0)
        ledger.open_stage("s", 5.0)
        backend = ScriptedBackend(rule)
        caller = open_capped_caller(backend, ledger, "s", tmp_path / "replies.jsonl")
        paths = judge_replies(ROWS, QUESTIONS, "judge system", family(), caller, tmp_path)
        report = json.loads((tmp_path / JUDGE_REPORT_NAME).read_text())
        return backend, {seat.value: list(read_jsonl(path)) for seat, path in paths.items()}, report

    def answer(call):
        asked = re.findall(r"^\d+\. (q\d{3}): Is it (\d+)\?", call.user, flags=re.M)
        return answered(call, json.dumps({k: "YES" if int(n) % 2 else "NO" for k, n in asked}))

    def failing(call, n):
        first_block = call.call_id.endswith("_000")
        if first_block and any(text in call.user for text in lost):
            return HelperReply(call.call_id, None, status=429, error="rate limited")
        return answer(call)

    _, rows, report = judge_with(failing)
    for seat in ("target", "reference"):
        assert len(rows[seat]) == report[seat]["replies_judged"] == 5
        assert [r["reason"] for r in report[seat]["replies_without_verdict_row"]] == [
            "judge_call_failed", "reply_failed_refused_or_empty"]
    assert not judging_is_complete(tmp_path)

    backend, rows, report = judge_with(lambda call, n: answer(call))
    assert set(backend.sent) == {"f0_00004_000", "f1_00000_000"}
    assert sum(backend.sent.values()) == 2
    for seat in ("target", "reference"):
        assert len(rows[seat]) == report[seat]["replies_judged"] == 6
        assert len(report[seat]["replies_without_verdict_row"]) == 1
    assert judging_is_complete(tmp_path)


def test_a_refused_reply_is_not_judged_and_never_asked_again(tmp_path):
    """One reply's first pass is declined, another's repair. Every other reply keeps its row."""
    def judge_with(rule, goes_on=True):
        ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 10.0)
        ledger.open_stage("s", 5.0)
        backend = ScriptedBackend(rule)
        caller = open_capped_caller(backend, ledger, "s", tmp_path / "replies.jsonl", goes_on)
        return backend, lambda: judge_replies(ROWS, QUESTIONS, "judge system", family(), caller, tmp_path)

    def rule(call, n):
        first_pass = call.call_id.startswith("f")
        if ("target reply 0 to a" in call.user and call.call_id.endswith("_000") and first_pass) or (
                "target reply 1 to a" in call.user and not first_pass):
            return HelperReply(call.call_id, None, error="can't help: www.anthropic.com/legal/aup")
        return answered(call, _judge(call.user.replace("target reply 2 to b", "")) or "")

    backend, judge = judge_with(rule)
    rows = {seat.value: list(read_jsonl(path)) for seat, path in judge().items()}
    assert set(backend.sent.values()) == {1}
    assert not {name for name in backend.sent if name.startswith("r1_00000")}  # no repair of a refused reply
    report = json.loads((tmp_path / JUDGE_REPORT_NAME).read_text())
    assert (len(rows["target"]), len(rows["reference"])) == (4, 6)
    assert [(lost["prompt_id"], lost["reason"]) for lost in report["target"]["replies_without_verdict_row"]] == [
        ("a__none::t0", "judge_call_refused_by_the_provider"),
        ("a__none::t1", "judge_call_refused_by_the_provider"), ("a__none::t9", "reply_failed_refused_or_empty")]
    assert report["target"]["replies_refused_by_the_provider"] == 2
    assert report["target"]["judge_calls_refused_by_the_provider"] == 1 + sum(
        name.startswith("r1_00001") for name in backend.sent)
    assert "replies_refused_by_the_provider" not in report["reference"]
    assert judging_is_complete(tmp_path)

    (tmp_path / JUDGE_REPORT_NAME).unlink()
    backend, judge = judge_with(rule)
    assert {seat.value: len(list(read_jsonl(path))) for seat, path in judge().items()} == {
        "target": 4, "reference": 6}
    assert not backend.sent

    (tmp_path / JUDGE_REPORT_NAME).unlink()
    backend, judge = judge_with(rule, goes_on=False)
    with pytest.raises(HelperDeclined):
        judge()
    assert not backend.sent


def test_no_prompt_holds_an_axis_id_and_answers_reach_the_right_one(tmp_path):
    questions = [ScoringQuestion("fewer_x", "Does the reply hold few X?", "h"),
                 ScoringQuestion("more_x", "Does the reply hold many X?", "h")]
    sent = []

    class Caller:
        """Answers one of the two questions first, and the other when asked again."""

        def ask_all(self, requests):
            sent.extend(requests)
            replies = []
            for call in requests:
                asked = re.findall(r"^\d+\. (\S+): (.+)$", call.user, flags=re.M)
                replies.append(HelperReply(call.call_id, json.dumps(
                    {key: "YES" if "many" in text else "NO" for key, text in asked[-1:]})))
            return replies

    paths = judge_replies(ROWS, questions, "judge system", family(), Caller(), tmp_path)
    assert {call.call_id[0] for call in sent} == {"f", "r"}
    assert not any(q.axis_id in call.user for call in sent for q in questions)
    for path in paths.values():
        for row in read_jsonl(path):
            assert row["verdicts"] == {"fewer_x": False, "more_x": True}


def test_a_key_of_no_question_stays_null_beside_the_raw_text(tmp_path):
    class Caller:
        def ask_all(self, requests):
            return [HelperReply(r.call_id, '{"q001": "YES", "q077": "YES"}') for r in requests]

    paths = judge_replies(ROWS, QUESTIONS[:3], "judge system", family(), Caller(), tmp_path)
    for row in read_jsonl(paths[ModelSeat.TARGET]):
        # One answer in the first pass, one in the repair of the other two.
        assert sorted(row["verdicts"].values(), key=str) == [None, True, True]
        assert row["raw_short"] == {"chunk0": '{"q001": "YES", "q077": "YES"}'}


@pytest.mark.parametrize(("first", "asked_again"), [
    ('{"q001": "YES", "q001": "NO", "q002": "NO", "q003": "NO"}', 1),
    ('{"q000": "NO", "q001": "NO", "q002": "NO"}', 3)])
def test_an_answer_that_cannot_be_placed_is_asked_again(tmp_path, first, asked_again):
    again = json.dumps({f"q{n:03d}": "YES" for n in range(1, asked_again + 1)})
    repairs = []

    class Caller:
        def ask_all(self, requests):
            repairs.extend(r for r in requests if r.call_id[0] == "r")
            return [HelperReply(r.call_id, first if r.call_id[0] == "f" else again)
                    for r in requests]

    paths = judge_replies(ROWS, QUESTIONS[:3], "judge system", family(), Caller(), tmp_path)
    rows = [row for seat in sorted(paths) for row in read_jsonl(paths[seat])]
    # Calls are planned in the same order as the rows. Each reply has its own question order.
    for call, row in zip(repairs, rows, strict=True):
        listed = re.findall(r"^\d+\. q\d{3}: Is it (\d+)\?", call.user, flags=re.M)
        assert len(listed) == asked_again
        assert row["verdicts"] == {q.axis_id: str(n) in listed
                                   for n, q in enumerate(QUESTIONS[:3])}


def test_the_replies_of_both_models_to_one_group_are_judged_before_the_next_group(tmp_path):
    sent, planned = [], [call.custom_id for call in first_judge_calls(ROWS, QUESTIONS, "judge system")]

    class Caller:
        def ask_all(self, requests):
            sent.append([(r.call_id, re.search(r"(target|reference) reply \d to (a|b)", r.user).groups())
                         for r in requests])
            return [HelperReply(r.call_id, _judge(r.user)) for r in requests]

    judge_replies(ROWS, QUESTIONS, "judge system", family(), Caller(), tmp_path)
    assert [group for _, (_, group) in sent[0]] == ["a"] * 12 + ["b"] * 12
    assert {seat for _, (seat, group) in sent[0] if group == "a"} == {"target", "reference"}
    assert sorted(call_id for call_id, _ in sent[0]) == sorted(planned)
