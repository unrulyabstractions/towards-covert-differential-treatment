"""A lost network pauses the calls of a route, and only requests that never left are free."""

from __future__ import annotations

import json
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest
from spend_test_fakes import ScriptedBackend, answered, family, request

from src.family_grid import capped_helper_caller as chc
from src.family_grid import connection_pause
from src.family_grid.connection_pause import ConnectionLost
from src.family_grid.helper_call_pricing import call_bound_usd, tokens_cost_usd
from src.family_grid.helper_call_records import CapReached, HelperReply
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


def test_a_timeout_after_sending_is_charged_and_counts_as_an_attempt(tmp_path, capsys):
    backend = ScriptedBackend(lambda call, n: HelperReply(call.call_id, None, error="ReadTimeout"))
    ledger, caller = _open(tmp_path, backend)
    assert caller.ask_all([request("a")])[0].text is None
    assert backend.sent["a"] == 3 and capsys.readouterr().err == ""
    assert ledger.spent_usd("s") == pytest.approx(
        3 * call_bound_usd(backend.family.live_price, request("a")))


def test_an_unsent_request_uses_up_no_attempt(tmp_path):
    """Two paid failures around ten unsent requests leave the third attempt."""
    def rule(call, n):
        return (HelperReply(call.call_id, None, status=500, error="broken") if n in (0, 11)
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
    pause.sent(first, _unsent(request("x")))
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


def test_a_rate_limit_does_not_pause_the_route(tmp_path, capsys):
    backend = ScriptedBackend(lambda call, n: HelperReply(
        call.call_id, None, status=429, error="slow down") if n < 6 else answered(call, tokens=(0, 0)))
    ledger, caller = _open(tmp_path, backend)
    assert caller.ask_all([request("a")])[0].text == "ok"
    assert ledger.spent_usd("s") == 0 and backend.sent["a"] == 7
    assert capsys.readouterr().err == ""
