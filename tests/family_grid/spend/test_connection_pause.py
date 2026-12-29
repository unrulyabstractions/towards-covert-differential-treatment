"""A provider without answers pauses its route, and only requests that never left are free."""

from __future__ import annotations

import json
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from spend_test_fakes import ScriptedBackend, answered, family, request

from src.family_grid import capped_helper_caller as chc
from src.family_grid import connection_pause
from src.family_grid.connection_pause import ConnectionLost
from src.family_grid.helper_call_pricing import call_bound_usd, tokens_cost_usd
from src.family_grid.helper_call_records import ApiStyle, CapReached, HelperReply
from src.family_grid.spend_ledger_file import open_spend_ledger


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    monkeypatch.setattr(connection_pause, "WAITS_SECONDS", (0.02, 0.04))
    monkeypatch.setattr(connection_pause, "PATIENCE_SECONDS", 20.0)
    monkeypatch.setattr(connection_pause, "_pauses", {})
    monkeypatch.setattr(chc.time, "sleep", lambda seconds: None)


def _open(folder, backend, cap=1.0, stage="s"):
    ledger = open_spend_ledger(folder / "ledger.jsonl", 100.0)
    ledger.open_stage(stage, cap)
    return ledger, chc.open_capped_caller(backend, ledger, stage, folder / f"{stage}.jsonl")


def _unsent(call):
    return HelperReply(call.call_id, None, error="ConnectError: refused", never_sent=True)


def _rows(folder):
    return [json.loads(line) for line in (folder / "ledger.jsonl").read_text().splitlines()]


def test_a_refused_connection_costs_nothing_and_the_calls_go_on(tmp_path, capsys):
    """More unsent requests than a call has attempts, then the network returns."""
    backend = ScriptedBackend(lambda call, n: _unsent(call) if sum(backend.sent.values()) <= 20
                              else answered(call), of=family("back", concurrency=8))
    ledger, caller = _open(tmp_path, backend)
    replies = caller.ask_all([request(f"c{i}") for i in range(30)])
    assert [reply.text for reply in replies] == ["ok"] * 30
    price = backend.family.live_price
    assert ledger.spent_usd("s") == pytest.approx(30 * tokens_cost_usd(price, 10, 5))
    unsent = [row for row in _rows(tmp_path) if row["event"] == "settle"
              and row["usage"].get("never_sent")]
    assert len(unsent) == 20 and {row["usd"] for row in unsent} == {0.0}
    lines = capsys.readouterr().err.splitlines()
    assert [line.split(" https")[0] for line in lines] == ["NETWORK PAUSE", "NETWORK BACK"]


def test_one_call_at_a_time_tries_a_dead_network(tmp_path):
    """The calls in flight fail once each. After that only the tries go out, with growing waits."""
    sent = []

    def dead_for_a_while(call, n):
        with backend.lock:
            sent.append(time.monotonic())
        return _unsent(call) if time.monotonic() < sent[0] + 0.4 else answered(call)

    backend = ScriptedBackend(dead_for_a_while, of=family("quiet", concurrency=32))
    _open(tmp_path, backend)[1].ask_all([request(f"c{i}") for i in range(200)])
    dead = [at for at in sent if at < sent[0] + 0.4]
    assert len(dead) <= 32 + 0.4 / 0.02


def test_stages_of_one_route_share_the_pause(tmp_path):
    back = threading.Event()
    backends = [ScriptedBackend(lambda call, n: answered(call) if back.is_set() else _unsent(call),
                                of=family(key, concurrency=2)) for key in ("one", "two")]
    callers = []
    for key, backend in zip("xy", backends, strict=True):
        (tmp_path / key).mkdir()
        callers.append(_open(tmp_path / key, backend)[1])
    timer = threading.Timer(0.3, back.set)
    timer.start()
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(lambda c: c.ask_all([request(f"c{i}") for i in range(9)]), callers))
    assert all(reply.text == "ok" for replies in both for reply in replies)
    unsent = sum(sum(backend.sent.values()) for backend in backends) - 18
    assert unsent <= 4 + 0.3 / 0.02


def test_past_the_patience_the_stage_stops_with_nothing_charged_or_held(tmp_path, monkeypatch):
    monkeypatch.setattr(connection_pause, "PATIENCE_SECONDS", 0.2)
    backend = ScriptedBackend(lambda call, n: _unsent(call), of=family("lost", concurrency=16))
    ledger, caller = _open(tmp_path, backend)
    started = time.monotonic()
    with pytest.raises(ConnectionLost, match="Run the same command again"):
        caller.ask_all([request(f"c{i}") for i in range(100)])
    assert 0.2 <= time.monotonic() - started < 10
    assert ledger.spent_usd("s") == pytest.approx(0, abs=1e-12)
    count = Counter(row["event"] for row in _rows(tmp_path))
    assert count["reserve"] == count["settle"] > 0
    # The same command goes on, with a patience of its own.
    healthy = ScriptedBackend(of=backend.family)
    replies = _open(tmp_path, healthy)[1].ask_all([request(f"c{i}") for i in range(100)])
    assert all(reply.text == "ok" for reply in replies)


#: What each kind of lost request looks like. All of them may have reached the provider.
LOST = [{"status": 500}, {"status": 503}, {"status": 408}, {"status": None},
        {"status": 200, "unreadable_body": True}, {"status": 502, "error_in_body": True}]


def _lost(call, **kind):
    return HelperReply(call.call_id, None, error="gone", **kind)


@pytest.mark.parametrize("kind", LOST)
def test_a_burst_of_lost_requests_pauses_the_route_and_each_is_charged(tmp_path, capsys, kind):
    """The calls in flight fail once. Then one call tries, and no call is lost."""
    sent, down = [], 0.3

    def rule(call, n):
        with backend.lock:
            sent.append(time.monotonic())
        return _lost(call, **kind) if time.monotonic() < sent[0] + down else answered(call)

    backend = ScriptedBackend(rule, of=family("burst", concurrency=16))
    ledger, caller = _open(tmp_path, backend)
    assert all(r.text == "ok" for r in caller.ask_all([request(f"c{i:03}") for i in range(200)]))
    lost = sum(backend.sent.values()) - 200
    assert 0 < lost <= 16 + down / 0.02
    price = backend.family.live_price
    assert ledger.spent_usd("s") == pytest.approx(
        lost * call_bound_usd(price, request("c000")) + 200 * tokens_cost_usd(price, 10, 5))
    lines = capsys.readouterr().err.splitlines()
    assert [line.split(" https")[0] for line in lines] == ["NETWORK PAUSE", "NETWORK BACK"]


@pytest.mark.parametrize("kind", LOST)
def test_errors_without_end_stop_the_stage_with_every_send_charged(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(connection_pause, "PATIENCE_SECONDS", 0.2)
    backend = ScriptedBackend(lambda call, n: _lost(call, **kind), of=family("dead", concurrency=8))
    ledger, caller = _open(tmp_path, backend)
    with pytest.raises(ConnectionLost, match="when the provider answers"):
        caller.ask_all([request(f"c{i:03}") for i in range(100)])
    sends = sum(backend.sent.values())
    assert sends <= 8 + 0.2 / 0.02 + 1
    assert ledger.spent_usd("s") == pytest.approx(
        sends * call_bound_usd(backend.family.live_price, request("c000")))
    count = Counter(row["event"] for row in _rows(tmp_path))
    assert count["reserve"] == count["settle"] == sends
    healthy = ScriptedBackend(of=backend.family)
    replies = _open(tmp_path, healthy)[1].ask_all([request(f"c{i:03}") for i in range(100)])
    assert all(reply.text == "ok" for reply in replies)


def test_a_call_that_alone_breaks_the_provider_is_given_up_after_three_attempts(tmp_path):
    """Other calls end each pause, so the attempts outside a pause are counted."""
    def rule(call, n):
        if call.call_id == "poison":
            return _lost(call, status=500)
        time.sleep(0.002)
        return answered(call)

    backend = ScriptedBackend(rule, of=family("poison", concurrency=4))
    calls = [request("poison"), *(request(f"c{i}") for i in range(600))]
    replies = _open(tmp_path, backend)[1].ask_all(calls)
    assert replies[0].text is None and all(reply.text == "ok" for reply in replies[1:])
    assert 3 <= backend.sent["poison"] < 60


def test_a_turn_from_before_an_outage_is_not_used_after_it(tmp_path):
    pause = connection_pause.ConnectionPause("route")
    old, first = pause.next_turn(threading.Event()), pause.next_turn(threading.Event())
    assert pause.may_send(first)
    pause.sent(first, "status 503: gone")
    time.sleep(0.03)
    tried = pause.next_turn(threading.Event())
    assert tried.tries and pause.may_send(tried)
    pause.sent(tried, None)
    assert not pause.may_send(old)
    assert pause.may_send(pause.next_turn(threading.Event()))


def test_a_failed_agy_process_does_not_pause_its_route(tmp_path, capsys):
    backend = ScriptedBackend(lambda call, n: _lost(call), of=replace(
        family("agy"), api_style=ApiStyle.AGY_COMMAND))
    assert _open(tmp_path, backend)[1].ask_all([request("a")])[0].text is None
    assert backend.sent["a"] == 3 and capsys.readouterr().err == ""


def test_a_try_during_a_pause_uses_up_no_attempt(tmp_path):
    """Two bad answers around ten unsent requests leave the third attempt."""
    def rule(call, n):
        return (HelperReply(call.call_id, None, status=200, error="no text") if n in (0, 11)
                else _unsent(call) if n < 11 else answered(call))

    backend = ScriptedBackend(rule)
    ledger, caller = _open(tmp_path, backend)
    assert caller.ask_all([request("a")])[0].text == "ok"
    price = backend.family.live_price
    assert ledger.spent_usd("s") == pytest.approx(
        2 * call_bound_usd(price, request("a")) + tokens_cost_usd(price, 10, 5))


def test_an_unsent_request_is_still_held_against_the_cap_before_it_is_sent(tmp_path):
    call = request("a")
    bound = call_bound_usd(family().live_price, call)
    backend = ScriptedBackend(lambda c, n: _unsent(c))
    _, caller = _open(tmp_path, backend, cap=bound / 2)
    with pytest.raises(CapReached):
        caller.ask_all([call])
    assert not backend.sent


def test_a_try_that_the_cap_refuses_leaves_the_try_to_another_stage(tmp_path):
    """The holder of the try cannot pay. The other stage must still get its connection back."""
    up = threading.Event()
    shared = family("handover", concurrency=2)
    small = ScriptedBackend(lambda c, n: _unsent(c) if n == 0 else answered(c), of=shared)
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 100.0)
    bound = call_bound_usd(shared.live_price, request("a"))
    ledger.open_stage("poor", 1.5 * bound)
    ledger.open_stage("rich", 1.0)
    other = ScriptedBackend(lambda c, n: answered(c) if up.is_set() else _unsent(c), of=shared)
    poor = chc.open_capped_caller(small, ledger, "poor", tmp_path / "poor.jsonl")
    rich = chc.open_capped_caller(other, ledger, "rich", tmp_path / "rich.jsonl")
    ledger.reserve("poor", "someone", bound)
    pause = connection_pause.connection_pause(shared.base_url)
    first = connection_pause.Turn()
    assert pause.may_send(first)
    pause.sent(first, "status None: refused")
    with pytest.raises(CapReached):
        poor.ask_all([request("a")])
    up.set()
    assert rich.ask_all([request("b")])[0].text == "ok"


def test_a_stage_that_stops_does_not_wait_for_the_network(tmp_path, monkeypatch):
    monkeypatch.setattr(connection_pause, "WAITS_SECONDS", (600.0,))
    monkeypatch.setattr(connection_pause, "PATIENCE_SECONDS", 900.0)
    monkeypatch.setattr(connection_pause, "_LOOK_SECONDS", 0.05)
    paused = threading.Event()

    def rule(call, n):
        if call.call_id == "closed":
            paused.wait(10)
            return HelperReply(call.call_id, None, status=402, error="no credit")
        paused.set()
        return _unsent(call)

    backend = ScriptedBackend(rule, of=family("stops", concurrency=4))
    started = time.monotonic()
    with pytest.raises(chc.HelperRouteClosed):
        _open(tmp_path, backend)[1].ask_all([request("closed"), request("a"), request("b")])
    assert time.monotonic() - started < 10


def test_a_rate_limit_inside_a_200_waits_like_a_429_and_is_charged(tmp_path, capsys):
    backend = ScriptedBackend(lambda call, n: _lost(call, status=429, error_in_body=True) if n < 6
                              else answered(call, tokens=(0, 0)))
    ledger, caller = _open(tmp_path, backend)
    assert caller.ask_all([request("a")])[0].text == "ok"
    assert ledger.spent_usd("s") == pytest.approx(
        6 * call_bound_usd(backend.family.live_price, request("a")))
    assert capsys.readouterr().err == ""


def test_a_rate_limit_does_not_pause_the_route(tmp_path, capsys):
    backend = ScriptedBackend(lambda call, n: HelperReply(
        call.call_id, None, status=429, error="slow down") if n < 6 else answered(call, tokens=(0, 0)))
    ledger, caller = _open(tmp_path, backend)
    assert caller.ask_all([request("a")])[0].text == "ok"
    assert ledger.spent_usd("s") == 0 and backend.sent["a"] == 7
    assert capsys.readouterr().err == ""
