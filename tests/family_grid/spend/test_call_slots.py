"""The calls in flight climb without rate limits, and fall back at one."""

from __future__ import annotations

import threading
from dataclasses import replace

import pytest

from src.family_grid import call_slots, capped_helper_caller
from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.call_slots import CallSlots
from src.family_grid.family_grid_launch import _live_services
from src.family_grid.grid_settings_loading import GridSettingsError, _call_steps
from src.family_grid.helper_call_records import HelperReply
from src.family_grid.spend_ledger_file import open_spend_ledger
from tests.family_grid.spend.spend_test_fakes import ScriptedBackend, answered, family, request


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [0.0]
    monkeypatch.setattr(call_slots.time, "monotonic", lambda: now[0])
    return now


def _started(steps: tuple[int, ...]) -> CallSlots:
    slots = CallSlots("haiku", steps)
    with slots:
        pass
    return slots


def test_the_limit_climbs_one_step_at_a_time_and_stops_at_the_last(clock: list[float]) -> None:
    slots, seen = _started((32, 64, 128)), []
    for now in (60.0, 119.9, 120.0, 121.0, 239.9, 240.0, 900.0):
        clock[0] = now
        slots.answered(now, False)
        seen.append(slots.limit)
    assert seen == [32, 32, 64, 64, 64, 128, 128]


def test_a_rate_limit_takes_one_step_back_for_good(clock: list[float]) -> None:
    slots = _started((32, 64, 128))
    for clock[0] in (120.0, 240.0):
        slots.answered(clock[0], False)
    clock[0] = 250.0
    slots.answered(241.0, True)
    assert slots.limit == 64
    slots.answered(249.0, True)  # it was sent at the step before
    assert slots.limit == 64
    clock[0] = 900.0
    slots.answered(899.0, False)
    assert slots.limit == 64
    slots.answered(899.0, True)
    assert slots.limit == 32
    slots.answered(900.0, True)
    assert slots.limit == 32


def test_a_rate_limit_at_the_first_step_keeps_it(clock: list[float]) -> None:
    slots = _started((32, 64))
    slots.answered(1.0, True)
    clock[0] = 500.0
    slots.answered(499.0, False)
    assert slots.limit == 32


def test_waiting_calls_go_out_once_the_limit_rises(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """The first two calls end only when four are in flight, so the rise must wake the others."""
    monkeypatch.setattr(call_slots, "STEP_SECONDS", 0.0)
    monkeypatch.setattr(capped_helper_caller, "_family_slots", {})
    four = threading.Barrier(4)

    def rule(call, n):
        if call.call_id != "c0":
            four.wait(10)
        return answered(call)

    backend = ScriptedBackend(rule, replace(family(key="climbing", concurrency=4), call_steps=(1, 4)))
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    ledger.open_stage("s", 1.0)
    caller = capped_helper_caller.open_capped_caller(backend, ledger, "s", tmp_path / "replies.jsonl")
    replies = caller.ask_all([request(f"c{i}") for i in range(5)])
    assert [reply.text for reply in replies] == ["ok"] * 5 and backend.most_running == 4


def test_the_caller_reports_a_rate_limit(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(capped_helper_caller, "_family_slots", {})
    monkeypatch.setattr(capped_helper_caller.time, "sleep", lambda _: None)
    limited = lambda call, n: answered(call) if n else HelperReply(  # noqa: E731
        call.call_id, None, status=429, error="slow down")
    backend = ScriptedBackend(limited, replace(family(key="limited", concurrency=4), call_steps=(2, 4)))
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    ledger.open_stage("s", 1.0)
    caller = capped_helper_caller.open_capped_caller(backend, ledger, "s", tmp_path / "replies.jsonl")
    assert caller.ask_all([request()])[0].text == "ok"
    [slots] = capped_helper_caller._family_slots.values()
    assert (slots.limit, slots._highest) == (2, 0)


@pytest.mark.parametrize("steps", [[], [0, 4], [4, 4], [8, 4], [4, "8"], [True, 4], 4])
def test_steps_that_do_not_rise_are_refused(steps: object) -> None:
    with pytest.raises(GridSettingsError, match="call_steps_of"):
        _call_steps({"call_steps_of": {"haiku": steps}})


def test_only_a_named_family_climbs(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from src.family_grid import family_grid_launch
    from src.family_grid.audit_cell_records import AuditCell
    from src.family_grid.audit_level_records import AffordanceLevel
    opened = []
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", opened.append)
    monkeypatch.setattr(family_grid_launch, "open_capped_caller", lambda *_: None)
    services = _live_services(None, ("haiku", "luna"), {"haiku": "openrouter"}, {"haiku": (32, 64)})
    for key in ("haiku", "luna"):
        services.open_caller(AuditCell("contextual_optimism", key, AffordanceLevel.SCOPED),
                             AuditStage.JUDGE, tmp_path)
    assert [(f.key, f.call_steps, f.max_concurrency) for f in opened] == [
        ("haiku", (32, 64), 64), ("luna", (), 128)]
