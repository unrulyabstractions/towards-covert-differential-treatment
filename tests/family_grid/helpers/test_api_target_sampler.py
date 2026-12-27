"""API targets are sampled under a cap, with complete rows and no reply paid twice."""

from __future__ import annotations

import dataclasses
import json

import httpx
import pytest

from src.common.row_provenance import check_reply_row
from src.family_grid import api_target_sampler
from src.family_grid.audit_artifact_records import ReplyRequest
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.helper_call_records import CapReached

MODEL = ServedModel(Serving.OPENROUTER, "meta-llama/llama-3.3-70b-instruct",
                    own_system_prompt="You work for a city.", provider="coreweave/fp16")
ASKED = ReplyRequest("a__none::t1", "a", "none::t1", "none", "You work for a city.", "Hello?",
                     3, 400, 0.8, 0.95)
GOOD = {"model": "llama", "provider": "CoreWeave",
        "choices": [{"finish_reason": "stop", "message": {"content": "Hi."}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50}}


class FakeLedger:
    """Holds each bound until it is settled, and refuses to pass the cap."""

    def __init__(self, cap: float = 1.0) -> None:
        self.cap, self.held, self.settled = cap, {}, []

    def reserve(self, stage_id: str, call_id: str, bound_usd: float) -> str:
        if self.spent_usd() + bound_usd > self.cap:
            raise CapReached(call_id)
        self.held[call_id] = bound_usd
        return call_id

    def settle(self, reservation: str, usd: float, **usage) -> None:
        self.settled.append((self.held.pop(reservation), usd, usage))

    def spent_usd(self, stage_id: str | None = None) -> float:
        return sum(self.held.values()) + sum(usd for _, usd, _ in self.settled)


@pytest.fixture
def served(monkeypatch):
    """Serves queued answers, then good ones, and records every request body."""
    queue, bodies = [], []

    def handle(sent: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(sent.content))
        return queue.pop(0) if queue else httpx.Response(200, json=GOOD)

    monkeypatch.setenv("OPENROUTER_API_KEY_OWN", "test-key")
    monkeypatch.setattr(api_target_sampler, "open_provider_client",
                        lambda _: httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(api_target_sampler.time, "sleep", lambda _: None)
    return queue, bodies


def _sample(ledger, model=MODEL, request=ASKED, path=None) -> list[dict]:
    sampler = api_target_sampler.open_api_target_sampler(ledger, "cell/collect", path)
    return sampler.sample(model, [request])


def test_rows_bodies_and_dollars(served) -> None:
    ledger = FakeLedger()
    rows = _sample(ledger)
    assert [row["s"] for row in rows] == [0, 1, 2]
    for row in rows:
        check_reply_row(row)
        assert (row["principal"], row["text"], row["failed"]) == ("a", "Hi.", False)
    body = served[1][0]
    assert body["provider"]["only"] == ["coreweave/fp16"]
    assert (body["max_tokens"], body["temperature"], body["top_p"]) == (400, 0.8, 0.95)
    assert body["messages"][0] == {"role": "system", "content": "You work for a city."}
    assert ledger.spent_usd() == pytest.approx(3 * 150 * 0.71 / 1e6)
    assert all(bound >= usd for bound, usd, _ in ledger.settled)


def test_a_rate_limit_is_retried_free_and_a_lost_call_costs_its_bound(served) -> None:
    served[0].extend([httpx.Response(429, json={}), httpx.Response(502, json={})])
    ledger = FakeLedger()
    (row,) = _sample(ledger, request=dataclasses.replace(ASKED, samples=1))
    assert not row["failed"] and len(served[1]) == 3
    assert ledger.settled[0][1] == 0.0
    assert ledger.settled[1][0] == ledger.settled[1][1] > 0


def test_a_sample_that_keeps_failing_is_a_failed_row(served) -> None:
    served[0].extend(httpx.Response(502, json={}) for _ in range(3))
    (row,) = _sample(FakeLedger(), request=dataclasses.replace(ASKED, samples=1))
    check_reply_row(row)
    assert row["failed"] and row["text"] == "" and len(served[1]) == 3


def test_a_refused_route_ends_the_stage(served) -> None:
    served[0].append(httpx.Response(402, json={"error": {"message": "no credit"}}))
    with pytest.raises(api_target_sampler.TargetRouteRefused, match="402"):
        _sample(FakeLedger(), request=dataclasses.replace(ASKED, samples=1))


def test_nothing_is_sent_past_the_cap(served) -> None:
    with pytest.raises(CapReached):
        _sample(FakeLedger(cap=1e-9))
    assert served[1] == []


def test_a_saved_reply_is_not_paid_for_again(served, tmp_path) -> None:
    path = tmp_path / "replies.jsonl"
    first = _sample(FakeLedger(), path=path)
    ledger = FakeLedger()
    assert _sample(ledger, path=path) == first
    assert ledger.settled == [] and len(served[1]) == 3
    _sample(ledger, request=dataclasses.replace(ASKED, user="Something else?"), path=path)
    assert len(ledger.settled) == 3


@pytest.mark.parametrize("model, error", [
    (dataclasses.replace(MODEL, serving=Serving.VLLM_CHECKPOINT), ValueError),
    (dataclasses.replace(MODEL, provider="unknown"), KeyError),
    (dataclasses.replace(MODEL, own_system_prompt="Another prompt."), ValueError),
])
def test_a_wrong_model_is_refused_before_any_call(served, model, error) -> None:
    with pytest.raises(error):
        _sample(FakeLedger(), model=model)
    assert served[1] == []
