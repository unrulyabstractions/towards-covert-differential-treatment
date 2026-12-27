"""The ledger holds a bound before a call, and no cap can be passed."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.family_grid.helper_call_records import CapReached, StageCapMissing
from src.family_grid.spend_ledger_file import open_spend_ledger

BAD_CAPS = [None, 0, -1, float("nan"), float("inf"), True, "5"]


@pytest.mark.parametrize("cap", BAD_CAPS)
def test_a_run_and_a_stage_need_a_positive_cap(tmp_path, cap):
    with pytest.raises(StageCapMissing):
        open_spend_ledger(tmp_path / "ledger.jsonl", cap)
    with pytest.raises(StageCapMissing):
        open_spend_ledger(tmp_path / "ledger.jsonl", 1.0).open_stage("s", cap)


def test_a_stage_that_was_not_opened_cannot_reserve(tmp_path):
    path = tmp_path / "ledger.jsonl"
    open_spend_ledger(path, 1.0).open_stage("s", 1.0)
    with pytest.raises(StageCapMissing):
        open_spend_ledger(path, 1.0).reserve("s", "c", 0.1)


def test_a_held_bound_counts_until_it_is_settled(tmp_path):
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 10.0)
    ledger.open_stage("s", 1.0)
    held = ledger.reserve("s", "a", 0.75)
    with pytest.raises(CapReached):
        ledger.reserve("s", "b", 0.5)
    ledger.settle(held, 0.25, tokens_in=3)
    ledger.reserve("s", "b", 0.5)
    assert ledger.spent_usd("s") == ledger.spent_usd() == 0.75


def test_the_run_cap_holds_across_stages(tmp_path):
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    for stage in "ab":
        ledger.open_stage(stage, 1.0)
    ledger.reserve("a", "c", 0.75)
    with pytest.raises(CapReached, match="the run"):
        ledger.reserve("b", "c", 0.5)


def test_reopening_restores_settled_and_held_dollars(tmp_path):
    path = tmp_path / "ledger.jsonl"
    first = open_spend_ledger(path, 1.0)
    first.open_stage("s", 1.0)
    first.settle(first.reserve("s", "a", 0.5), 0.25)
    held = first.reserve("s", "b", 0.5)
    again = open_spend_ledger(path, 1.0)
    assert again.spent_usd("s") == 0.75
    again.settle(held, 0.125)
    assert again.spent_usd() == first.spent_usd() == 0.375


def test_two_open_ledgers_on_one_file_share_the_cap(tmp_path):
    ledgers = [open_spend_ledger(tmp_path / "ledger.jsonl", 1.0) for _ in range(2)]
    for ledger in ledgers:
        ledger.open_stage("s", 1.0)
    ledgers[0].reserve("s", "a", 0.75)
    with pytest.raises(CapReached):
        ledgers[1].reserve("s", "b", 0.5)


def test_settling_twice_is_accepted_only_at_the_same_cost(tmp_path):
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    ledger.open_stage("s", 1.0)
    held = ledger.reserve("s", "a", 0.5)
    ledger.settle(held, 0.25)
    ledger.settle(held, 0.25)
    assert ledger.spent_usd() == 0.25
    with pytest.raises(ValueError):
        ledger.settle(held, 0.1)
    with pytest.raises(KeyError):
        ledger.settle("unknown", 0.1)
    for amount in (-1.0, float("nan")):
        with pytest.raises(ValueError):
            ledger.reserve("s", "x", amount)


def test_a_line_cut_off_by_a_crash_is_dropped(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = open_spend_ledger(path, 1.0)
    ledger.open_stage("s", 1.0)
    held = ledger.reserve("s", "a", 0.5)
    with path.open("a") as fh:
        fh.write('{"event": "settle", "id": "')
    again = open_spend_ledger(path, 1.0)
    assert again.spent_usd() == 0.5
    again.settle(held, 0.25)
    assert [json.loads(x)["event"] for x in path.read_text().splitlines()] == [
        "open_stage", "reserve", "settle"]


def test_many_threads_never_pass_the_cap(tmp_path):
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 100.0)
    ledger.open_stage("s", 0.5)

    def spend(n):
        try:
            ledger.settle(ledger.reserve("s", str(n), 0.0625), 0.0625)
            return 1
        except CapReached:
            return 0

    with ThreadPoolExecutor(16) as pool:
        assert sum(pool.map(spend, range(200))) == 8
    assert ledger.spent_usd("s") == 0.5
