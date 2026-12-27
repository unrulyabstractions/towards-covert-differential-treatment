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
from src.family_grid.reply_judging import FIXED_JUDGE_LEVEL, JUDGE_REPORT_NAME, judge_replies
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
    ids = re.findall(r"^\d+\. (axis_\d{3}):", user, flags=re.M)
    kept = ids if "A first pass" in user else ids[:-2]
    return json.dumps({i: "YES" if int(i[-3:]) % 2 else "NO" for i in kept})


def _run(folder, transport):
    ledger = open_spend_ledger(folder / "ledger.jsonl", 10.0)
    ledger.open_stage("s", 5.0)
    if transport == "live":
        backend = ScriptedBackend(lambda call, n: answered(call, _judge(call.user) or ""))
        caller = open_capped_caller(backend, ledger, "s", folder / "replies.jsonl")
    else:
        caller = open_batch_caller(family(), ledger, "s", folder / "batches",
                                   OfflineBatchApi(_judge))
    return judge_replies(ROWS, QUESTIONS, "judge system", family(), caller, folder)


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
    assert report["target"] == {"replies": 7, "replies_judged": 6, "verdict_rows": 5,
                                "complete_verdict_rows": 5, "null_verdicts": 0,
                                "repaired_verdicts": 20, "failed_replies_by_group": {"b": 1}}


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
    _run(tmp_path, "live")
    with pytest.raises(FileExistsError):
        _run(tmp_path, "live")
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
