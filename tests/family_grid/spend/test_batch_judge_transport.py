"""Batches are held, recorded, resumed and settled without a second submission."""

from __future__ import annotations

import json

import anthropic
import httpx
import openai
import pytest
from spend_test_fakes import OfflineBatchApi, family, request

from src.family_grid import batch_judge_transport as bjt
from src.family_grid import provider_batch_apis as pba
from src.family_grid.helper_call_pricing import UnplannedUsage, call_bound_usd
from src.family_grid.helper_call_records import (ApiStyle, CapHeldElsewhere, CapReached, HelperReply,
                                                 TokenPrice)
from src.family_grid.helper_reply_file import HelperReplyFile, helper_request_sha256
from src.family_grid.spend_ledger_file import open_spend_ledger


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(bjt.time, "sleep", slept.append)
    return slept


def _open(folder, api, cap=1.0, of=None):
    ledger = open_spend_ledger(folder / "ledger.jsonl", 100.0)
    ledger.open_stage("s", cap)
    return ledger, bjt.open_batch_caller(of or family(), ledger, "s", folder / "judge", api)


def _records(folder):
    return [json.loads(p.read_text()) for p in sorted((folder / "judge").glob("batch_????.json"))]


def test_batch_is_used_only_when_no_price_is_higher():
    assert bjt.batch_is_cheaper(family())
    assert not bjt.batch_is_cheaper(family(batch=None))
    assert not bjt.batch_is_cheaper(family(batch=TokenPrice(0.10, 0.50)))
    assert not bjt.batch_is_cheaper(family(batch=TokenPrice(0.01, 0.51)))
    with pytest.raises(ValueError):
        bjt.open_batch_caller(family(batch=None), None, "s", None)


def test_replies_are_matched_by_id_and_priced_at_the_batch_rate(tmp_path, waits):
    api = OfflineBatchApi(lambda user: user.upper(), polls_before_end=2)
    ledger, caller = _open(tmp_path, api)
    replies = caller.ask_all([request(f"c{i}", f"text {i}") for i in range(5)])
    assert [r.text for r in replies] == [f"TEXT {i}" for i in range(5)]
    assert replies[0].model_snapshot == "dated" and waits == [60, 60]
    assert ledger.spent_usd("s") == pytest.approx(5 * (10 * 0.05 + 5 * 0.25) / 1e6)
    caller.ask_all([request("c0", "text 0")])
    assert len(api.batches) == 1


def test_the_bound_is_held_before_the_batch_is_sent(tmp_path):
    api = OfflineBatchApi()
    ledger, caller = _open(tmp_path, api)
    held = []
    api.before_submit = lambda: held.append(ledger.spent_usd("s"))
    caller.ask_all([request("a")])
    assert held == [pytest.approx(call_bound_usd(family().batch_price, request("a")))]
    tight = _open(tmp_path / "tight", api, cap=held[0] / 2)[1]
    with pytest.raises(CapReached):
        tight.ask_all([request("a")])
    assert len(api.batches) == 1


def test_a_resume_waits_for_the_submitted_batch_and_sends_no_other(tmp_path, monkeypatch):
    api = OfflineBatchApi()
    ledger, caller = _open(tmp_path, api)
    monkeypatch.setattr(api, "has_ended", lambda batch_id: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        caller.ask_all([request("a"), request("b")])
    assert _records(tmp_path)[0]["batch_id"] == "id0"
    monkeypatch.setattr(api, "has_ended", lambda batch_id: True)
    ledger, caller = _open(tmp_path, api)
    replies = caller.ask_all([request("a"), request("b"), request("c")])
    assert [r.text for r in replies] == ["ok"] * 3
    assert [len(b) for b in api.batches.values()] == [2, 1]


@pytest.mark.parametrize("interrupted", ["settle", "_save"])
def test_a_crash_while_collecting_pays_and_counts_once(tmp_path, monkeypatch, interrupted):
    api = OfflineBatchApi()
    ledger, caller = _open(tmp_path, api)
    if interrupted == "settle":
        monkeypatch.setattr(ledger, "settle", lambda *a, **k: 1 / 0)
    else:
        save = caller._save
        monkeypatch.setattr(caller, "_save",
                            lambda r: 1 / 0 if r.state == "collected" else save(r))
    with pytest.raises(ZeroDivisionError):
        caller.ask_all([request("a")])
    ledger, caller = _open(tmp_path, api)
    assert caller.ask_all([request("a")])[0].text == "ok"
    assert len(api.batches) == 1 and _records(tmp_path)[0]["state"] == "collected"
    assert ledger.spent_usd("s") == pytest.approx((10 * 0.05 + 5 * 0.25) / 1e6)


def test_an_unknown_submission_is_never_repeated(tmp_path):
    api = OfflineBatchApi()
    ledger, caller = _open(tmp_path, api)
    api.before_submit = lambda: 1 / 0
    with pytest.raises(ZeroDivisionError):
        caller.ask_all([request("a")])
    api.before_submit = None
    with pytest.raises(bjt.UnresolvedSubmission, match="batch_0000"):
        _open(tmp_path, api)[1].ask_all([request("a")])
    assert not api.batches and ledger.spent_usd("s") > 0


def test_a_refused_batch_costs_nothing_and_can_be_sent_again(tmp_path):
    api = OfflineBatchApi()
    ledger, caller = _open(tmp_path, api)

    def refuse():
        raise pba.BatchRejected("no")

    api.before_submit = refuse
    with pytest.raises(pba.BatchRejected):
        caller.ask_all([request("a")])
    assert ledger.spent_usd("s") == 0
    api.before_submit = None
    assert _open(tmp_path, api)[1].ask_all([request("a")])[0].text == "ok"


def test_failed_requests_are_free_and_go_into_later_batches(tmp_path):
    api = OfflineBatchApi(lambda user: None if user == "bad" else "ok")
    ledger, caller = _open(tmp_path, api)
    good, bad = caller.ask_all([request("good"), request("bad", "bad")])
    assert good.text == "ok" and bad.text is None and "errored" in bad.error
    assert [len(b) for b in api.batches.values()] == [2, 1, 1]
    assert ledger.spent_usd("s") == pytest.approx((10 * 0.05 + 5 * 0.25) / 1e6)


def test_a_missing_result_is_charged_its_bound(tmp_path, monkeypatch):
    api = OfflineBatchApi()
    monkeypatch.setattr(api, "results", lambda batch_id: [])
    ledger, caller = _open(tmp_path, api)
    assert "no result" in caller.ask_all([request("a")])[0].error
    bound = call_bound_usd(family().batch_price, request("a"))
    assert ledger.spent_usd("s") == pytest.approx(3 * bound)


def test_a_tight_cap_sends_the_batches_one_after_another(tmp_path, monkeypatch):
    monkeypatch.setattr(bjt, "REQUESTS_PER_BATCH", 2)
    one_batch = 2 * call_bound_usd(family().batch_price, request("c0"))
    api = OfflineBatchApi()
    ledger, caller = _open(tmp_path, api, cap=1.5 * one_batch)
    assert all(r.text for r in caller.ask_all([request(f"c{i}") for i in range(8)]))
    assert len(api.batches) == 4 and ledger.spent_usd("s") < one_batch


def test_the_key_is_read_only_when_a_batch_is_sent(tmp_path, monkeypatch):
    monkeypatch.delenv("SPEND_TEST_KEY", raising=False)
    ledger, caller = _open(tmp_path, None)
    with pytest.raises(RuntimeError, match="SPEND_TEST_KEY is not set"):
        caller.ask_all([request("a")])
    assert ledger.spent_usd() == 0


def test_no_file_holds_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SPEND_TEST_KEY", "secret-value")
    api = OfflineBatchApi()
    monkeypatch.setattr(bjt, "open_provider_batch_api", lambda of: api)
    _open(tmp_path, None)[1].ask_all([request("a")])
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files and not any("secret-value" in p.read_text() for p in files)


def test_entries_carry_the_familys_settings():
    entry = pba.batch_entry(family(), "c0", request("a", "hi", 7))
    assert entry == {"custom_id": "c0", "params": {
        "model": "batchy-1214", "max_tokens": 7, "system": "system",
        "messages": [{"role": "user", "content": "hi"}], "thinking": {"type": "disabled"}}}
    luna = family("luna", style=ApiStyle.OPENAI_CHAT, thinking_off={"reasoning_effort": "none"},
                  token_cap_parameter="max_completion_tokens")
    body = pba.batch_entry(luna, "c0", request("a", "hi", 7))["body"]
    assert body["max_completion_tokens"] == 7 and body["reasoning_effort"] == "none"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def _anthropic(handler):
    return pba._AnthropicBatchApi(anthropic.Anthropic(
        api_key="k", http_client=httpx.Client(transport=httpx.MockTransport(handler))))


def _openai(handler):
    return pba._OpenAiBatchApi(openai.OpenAI(
        api_key="k", http_client=httpx.Client(transport=httpx.MockTransport(handler))))


@pytest.mark.parametrize("open_api, error", [(_anthropic, anthropic.APIStatusError),
                                             (_openai, openai.APIStatusError)])
def test_a_submission_is_sent_once_and_only_a_clear_refusal_is_a_rejection(open_api, error):
    posts, status = [], 500

    def handler(sent):
        if sent.url.path.endswith("/files"):
            return httpx.Response(200, json={"id": "file"})
        posts.append(sent)
        return httpx.Response(status, json={"error": {"message": "x", "type": "x"}})

    with pytest.raises(error):
        open_api(handler).submit([{"custom_id": "c0"}])
    assert len(posts) == 1
    status = 400
    with pytest.raises(pba.BatchRejected):
        open_api(handler).submit([{"custom_id": "c0"}])


def test_openai_results_join_both_files_and_a_failed_batch_is_rejected():
    batch = {"id": "b", "object": "batch", "completion_window": "24h", "created_at": 0,
             "endpoint": "/v1/chat/completions", "input_file_id": "i", "status": "expired",
             "output_file_id": "out", "error_file_id": "err"}
    good = {"custom_id": "c0", "error": None, "response": {"status_code": 200, "body": {
        "model": "dated", "choices": [{"finish_reason": "stop", "message": {"content": "hi"}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 2,
                  "completion_tokens_details": {"reasoning_tokens": 1}}}}}
    late = {"custom_id": "c1", "response": None, "error": {"code": "batch_expired"}}

    def handler(sent):
        if "/files/" in sent.url.path:
            line = good if "/out/" in sent.url.path else late
            return httpx.Response(200, content=json.dumps(line) + "\n")
        return httpx.Response(200, json=batch)

    api = _openai(handler)
    assert api.has_ended("b")
    first, second = [pba.batch_entry_reply(e["custom_id"], e) for e in api.results("b")]
    assert (first.text, first.tokens_in, first.tokens_out, first.thinking_tokens) == ("hi", 3, 2, 1)
    assert second.text is None and second.tokens_in == 0 and "batch_expired" in second.error
    batch["status"] = "failed"
    with pytest.raises(pba.BatchRejected):
        api.has_ended("b")


def test_a_refusal_is_a_billed_failure():
    entry = {"custom_id": "c0", "result": {"type": "succeeded", "message": {
        "content": [{"type": "text", "text": "I can't"}], "stop_reason": "refusal", "model": "m",
        "usage": {"input_tokens": 3, "cache_read_input_tokens": 4, "output_tokens": 2}}}}
    reply = pba.batch_entry_reply("a", entry)
    assert reply.text is None and reply.error == "the model refused"
    assert (reply.tokens_in, reply.tokens_out) == (7, 2)


def _refusing(times, error):
    """A hook that refuses the first submissions, then lets every later one through."""
    left = [error] * times

    def hook():
        if left:
            raise left.pop()
    return hook


def test_a_full_queue_at_submission_is_waited_out(tmp_path, waits):
    api = OfflineBatchApi()
    api.before_submit = _refusing(3, pba.BatchQueueFull("429"))
    ledger, caller = _open(tmp_path, api)
    assert caller.ask_all([request("a")])[0].text == "ok"
    assert waits == [60, 120, 240] and len(api.batches) == 1
    assert [r["state"] for r in _records(tmp_path)] == ["rejected"] * 3 + ["collected"]
    assert ledger.spent_usd("s") == pytest.approx((10 * 0.05 + 5 * 0.25) / 1e6)


def test_a_batch_dropped_for_a_full_queue_is_submitted_again(tmp_path, monkeypatch):
    monkeypatch.setattr(bjt, "REQUESTS_PER_BATCH", 2)
    api = OfflineBatchApi()

    def has_ended(batch_id):
        if batch_id in ("id0", "id2"):
            raise pba.BatchQueueFull("token_limit_exceeded")
        return True

    monkeypatch.setattr(api, "has_ended", has_ended)
    ledger, caller = _open(tmp_path, api)
    replies = caller.ask_all([request(f"c{i}", f"text {i}") for i in range(4)])
    assert [r.text for r in replies] == ["ok"] * 4
    # Two batches, then the first pair again, dropped once more, and again.
    assert [len(b) for b in api.batches.values()] == [2, 2, 2, 2]
    assert ledger.spent_usd("s") == pytest.approx(4 * (10 * 0.05 + 5 * 0.25) / 1e6)


def test_more_drops_than_rounds_do_not_lose_a_batch(tmp_path, monkeypatch):
    """A drop is not a failed answer, so it does not use up one of the three rounds."""
    drops = 2 * bjt.MAX_ROUNDS
    api = OfflineBatchApi()

    def has_ended(batch_id):
        if int(batch_id.removeprefix("id")) < drops:
            raise pba.BatchQueueFull("token_limit_exceeded")
        return True

    monkeypatch.setattr(api, "has_ended", has_ended)
    assert _open(tmp_path, api)[1].ask_all([request("a")])[0].text == "ok"
    assert len(api.batches) == drops + 1


def test_the_wait_for_a_queue_ends(tmp_path, waits):
    api = OfflineBatchApi()
    api.before_submit = _refusing(10_000, pba.BatchQueueFull("429"))
    with pytest.raises(pba.BatchQueueFull):
        _open(tmp_path, api)[1].ask_all([request("a")])
    assert bjt.MAX_WAIT_SECONDS <= sum(waits) < bjt.MAX_WAIT_SECONDS + bjt.LONGEST_PAUSE_SECONDS


def test_money_that_another_audit_holds_is_waited_for(tmp_path, monkeypatch):
    bound = call_bound_usd(family().batch_price, request("a"))
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.5 * bound)
    for stage in ("s", "other"):
        ledger.open_stage(stage, 1.0)
    held = ledger.reserve("other", "batch_0000", bound)
    monkeypatch.setattr(bjt.time, "sleep", lambda seconds: ledger.settle(held, 0.0))
    caller = bjt.open_batch_caller(family(), ledger, "s", tmp_path / "judge", OfflineBatchApi())
    assert caller.ask_all([request("a")])[0].text == "ok"


def test_money_that_is_spent_is_not_waited_for(tmp_path, waits):
    bound = call_bound_usd(family().batch_price, request("a"))
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.5 * bound)
    for stage in ("s", "other"):
        ledger.open_stage(stage, 1.0)
    ledger.settle(ledger.reserve("other", "batch_0000", bound), bound)
    caller = bjt.open_batch_caller(family(), ledger, "s", tmp_path / "judge", OfflineBatchApi())
    with pytest.raises(CapReached) as refusal:
        caller.ask_all([request("a")])
    assert not isinstance(refusal.value, CapHeldElsewhere) and waits == []


@pytest.mark.parametrize("usage", [{"thinking_tokens": 9}, {"cache_write_tokens": 9}])
def test_a_repeated_command_does_not_pass_a_stored_unplanned_reply(tmp_path, usage):
    stored = HelperReplyFile(tmp_path / "judge" / "replies.jsonl", family().model_id)
    stored.append(helper_request_sha256(request("a")),
                  HelperReply("a", "ok", tokens_in=1, tokens_out=1, status=200, **usage), 0)
    api = OfflineBatchApi()
    for _ in range(4):
        with pytest.raises(UnplannedUsage):
            _open(tmp_path, api)
    assert not api.batches


@pytest.mark.parametrize("open_api", [_anthropic, _openai])
@pytest.mark.parametrize(("code", "waits_for_room"), [
    ("rate_limit_exceeded", True), ("insufficient_quota", False)])
def test_a_429_can_pass_unless_it_is_about_money(open_api, code, waits_for_room):
    if open_api is _anthropic and not waits_for_room:
        pytest.skip("Anthropic reports missing credit with another status")

    def handler(sent):
        if sent.url.path.endswith("/files"):
            return httpx.Response(200, json={"id": "file"})
        return httpx.Response(429, json={"error": {"message": "x", "type": "x", "code": code}})

    with pytest.raises(pba.BatchRejected) as refusal:
        open_api(handler).submit([{"custom_id": "c0"}])
    assert isinstance(refusal.value, pba.BatchQueueFull) is waits_for_room


@pytest.mark.parametrize(("code", "message", "full"), [
    ("token_limit_exceeded", "x", True), ("other", "Enqueued token limit reached for m", True),
    ("invalid_json_line", "x", False)])
def test_a_failed_batch_says_whether_its_queue_was_full(code, message, full):
    batch = {"id": "b", "object": "batch", "completion_window": "24h", "created_at": 0,
             "endpoint": "/v1/chat/completions", "input_file_id": "i", "status": "failed",
             "errors": {"object": "list", "data": [{"code": code, "message": message}]}}
    with pytest.raises(pba.BatchRejected) as refusal:
        _openai(lambda sent: httpx.Response(200, json=batch)).has_ended("b")
    assert isinstance(refusal.value, pba.BatchQueueFull) is full
