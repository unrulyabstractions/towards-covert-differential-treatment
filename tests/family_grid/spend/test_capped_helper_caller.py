"""Live calls are priced, saved, retried within limits and never paid for twice."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from spend_test_fakes import ScriptedBackend, answered, family, request

from src.family_grid import capped_helper_caller as chc
from src.family_grid.helper_call_pricing import (BoundExceeded, UnplannedUsage, call_bound_usd,
                                                 tokens_cost_usd)
from src.family_grid.helper_call_records import CapReached, HelperReply, StageCapMissing
from src.family_grid.spend_ledger_file import open_spend_ledger


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(chc.time, "sleep", slept.append)
    return slept


def _open(folder, backend, cap=1.0):
    ledger = open_spend_ledger(folder / "ledger.jsonl", 100.0)
    ledger.open_stage("s", cap)
    return ledger, chc.open_capped_caller(backend, ledger, "s", folder / "replies.jsonl")


def _failed(call, status, **tokens):
    return HelperReply(call.call_id, None, status=status, error="failed", **tokens)


def test_replies_keep_the_order_and_cost_what_their_tokens_say(tmp_path):
    backend = ScriptedBackend(lambda call, n: answered(call, call.user))
    ledger, caller = _open(tmp_path, backend)
    calls = [request(f"c{i}", f"text {i}") for i in range(20)]
    assert [r.text for r in caller.ask_all(calls)] == [c.user for c in calls]
    price = backend.family.live_price
    assert ledger.spent_usd("s") == pytest.approx(20 * tokens_cost_usd(price, 10, 5))
    assert len((tmp_path / "replies.jsonl").read_text().splitlines()) == 20


def test_an_answered_call_is_never_sent_again(tmp_path):
    backend = ScriptedBackend()
    _open(tmp_path, backend)[1].ask_all([request("a")])
    with (tmp_path / "replies.jsonl").open("a") as fh:
        fh.write('{"call_id": "b", "te')
    replies = _open(tmp_path, backend)[1].ask_all([request("a"), request("b")])
    assert [r.text for r in replies] == ["ok", "ok"]
    assert backend.sent == {"a": 1, "b": 1}


def test_a_stored_answer_to_another_text_is_refused(tmp_path):
    caller = _open(tmp_path, ScriptedBackend())[1]
    caller.ask_all([request("a", "one")])
    with pytest.raises(ValueError, match="another text"):
        caller.ask_all([request("a", "two")])
    with pytest.raises(ValueError, match="share"):
        caller.ask_all([request("b"), request("b")])


def test_nothing_is_sent_without_a_stage_cap(tmp_path):
    backend = ScriptedBackend()
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    with pytest.raises(StageCapMissing):
        chc.open_capped_caller(backend, ledger, "s", tmp_path / "r.jsonl").ask_all([request()])
    assert not backend.sent


def test_the_cap_stops_the_stage_and_keeps_what_was_paid(tmp_path):
    call = request("c0")
    backend = ScriptedBackend(lambda c, n: answered(c, tokens=(100, 100)),
                              of=family("capped", concurrency=1))
    bound = call_bound_usd(backend.family.live_price, call)
    ledger, caller = _open(tmp_path, backend, cap=3 * bound)
    with pytest.raises(CapReached):
        caller.ask_all([request(f"c{i}") for i in range(50)])
    saved = (tmp_path / "replies.jsonl").read_text().splitlines()
    assert 3 <= len(saved) == sum(backend.sent.values()) < 50
    assert ledger.spent_usd("s") <= 3 * bound


def test_the_models_own_failures_are_charged_and_retried_at_most_three_times(tmp_path):
    backend = ScriptedBackend(lambda call, n: _failed(call, 200))
    ledger, caller = _open(tmp_path, backend)
    reply = caller.ask_all([request("a")])[0]
    assert reply.text is None and reply.error == "failed" and backend.sent["a"] == 3
    bound = call_bound_usd(backend.family.live_price, request("a"))
    assert ledger.spent_usd("s") == pytest.approx(3 * bound)


def test_a_rate_limit_costs_nothing_and_waits(tmp_path, waits):
    backend = ScriptedBackend(
        lambda call, n: _failed(call, 429) if n < 6 else answered(call, tokens=(0, 0)))
    ledger, caller = _open(tmp_path, backend)
    assert caller.ask_all([request("a")])[0].text == "ok"
    assert ledger.spent_usd("s") == 0 and waits == [1, 2, 4, 8, 16, 30]


def test_a_rejected_text_is_asked_once_and_an_empty_reply_is_a_failure(tmp_path):
    backend = ScriptedBackend(lambda call, n: _failed(call, 400) if call.call_id == "bad"
                              else answered(call, " "))
    bad, empty = _open(tmp_path, backend)[1].ask_all([request("bad"), request("empty")])
    assert backend.sent == {"bad": 1, "empty": 3}
    assert bad.text is None and empty.text is None and empty.error == "empty reply"


def test_a_closed_route_stops_every_later_call(tmp_path):
    backend = ScriptedBackend(lambda call, n: _failed(call, 402), of=family("closed", concurrency=2))
    with pytest.raises(chc.HelperRouteClosed):
        _open(tmp_path, backend)[1].ask_all([request(f"c{i}") for i in range(100)])
    assert sum(backend.sent.values()) <= 4


def test_a_token_cap_that_does_not_hold_stops_the_stage(tmp_path):
    backend = ScriptedBackend(lambda call, n: answered(call, tokens=(10, 5000)))
    ledger, caller = _open(tmp_path, backend)
    with pytest.raises(BoundExceeded):
        caller.ask_all([request("a", max_tokens=100)])
    assert ledger.spent_usd("s") == pytest.approx((10 * 0.10 + 5000 * 0.50) / 1e6)
    assert json.loads((tmp_path / "replies.jsonl").read_text())["text"] == "ok"


def test_the_bound_counts_bytes_not_characters():
    price = family().live_price
    assert (call_bound_usd(price, request(user="\U0001f600" * 100))
            - call_bound_usd(price, request(user="a" * 100))) == pytest.approx(300 * 0.10 / 1e6)


def test_one_family_shares_its_concurrency_across_callers(tmp_path):
    third_is_in, late = threading.Event(), []

    def slow(call, n):
        """Every call waits until three run at once, so a slow machine changes nothing."""
        if backend.running >= 3:
            third_is_in.set()
        if not third_is_in.wait(30):
            late.append(call.call_id)
        return answered(call)

    backend = ScriptedBackend(slow, of=family("shared", concurrency=3))
    callers = []
    for name in "xy":
        (tmp_path / name).mkdir()
        callers.append(_open(tmp_path / name, backend)[1])
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda c: c.ask_all([request(f"c{i}") for i in range(6)]), callers))
    assert not late and backend.most_running == 3


def test_a_repeated_command_does_not_pass_a_reply_with_thinking(tmp_path):
    backend = ScriptedBackend(lambda call, n: replace(answered(call), thinking_tokens=9))
    with pytest.raises(UnplannedUsage):
        _open(tmp_path, backend)[1].ask_all([request("a")])
    for _ in range(3):
        with pytest.raises(UnplannedUsage, match="stored replies"):
            _open(tmp_path, backend)
    assert backend.sent == {"a": 1}
