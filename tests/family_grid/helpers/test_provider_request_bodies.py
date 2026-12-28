"""The bodies of the two batch families, against the providers' documentation of 2026-12-27."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import anthropic
import httpx
import openai
import pytest

from src.family_grid import provider_batch_apis as pba
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.batch_judge_transport import REQUESTS_PER_BATCH, open_batch_caller
from src.family_grid.call_token_assumptions import assumed_call_tokens
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.helper_call_pricing import (PromptTooLong, UnplannedUsage, call_bound_usd,
                                                 check_planned_usage)
from src.family_grid.helper_call_records import ApiStyle, HelperReply, HelperRequest, TokenPrice
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_wire_format import helper_request_body, read_provider_reply
from src.family_grid.judge_gate_record import judge_inputs_sha256
from src.family_grid.pilot_fact_checks import PilotReplies, cache_probes, check_family_facts
from src.family_grid.spend_ledger_file import open_spend_ledger

#: Every top-level field a body may hold. Sampling fields are absent on purpose.
ALLOWED = {
    "haiku": {"model", "max_tokens", "messages", "system", "thinking"},
    "luna": {"model", "max_completion_tokens", "messages", "reasoning_effort",
             "prompt_cache_options"}}
CUSTOM_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def _request(role=HelperRole.JUDGE, user="Hi") -> HelperRequest:
    return HelperRequest("a::b c", role, "Be brief.", user, 16)


@pytest.mark.parametrize("role", list(HelperRole))
@pytest.mark.parametrize("key", ["haiku", "luna"])
def test_every_role_sends_only_documented_fields(key, role) -> None:
    body = helper_request_body(helper_family(key), _request(role))
    assert set(body) == ALLOWED[key]
    assert body["messages"][-1]["role"] == "user"


def test_the_fields_that_switch_thinking_and_cache_writes_off() -> None:
    haiku = helper_request_body(helper_family("haiku"), _request())
    luna = helper_request_body(helper_family("luna"), _request())
    assert haiku["thinking"] == {"type": "disabled"}
    assert luna["reasoning_effort"] == "none"
    assert luna["prompt_cache_options"] == {"mode": "explicit"}
    assert "prompt_cache_breakpoint" not in json.dumps(luna)
    assert [m["role"] for m in luna["messages"]] == ["developer", "user"]


def test_haiku_goes_through_the_sdk_and_every_kind_of_result_is_read() -> None:
    sent = {}
    message = {"id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
               "content": [{"type": "text", "text": "Yes."}], "stop_reason": "end_turn",
               "stop_sequence": None,
               "usage": {"input_tokens": 9, "output_tokens": 3,
                         "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                         "output_tokens_details": {"thinking_tokens": 2}}}
    results = [
        {"custom_id": "c1", "result": {"type": "expired"}},
        {"custom_id": "c0", "result": {"type": "succeeded", "message": message}},
        {"custom_id": "c2", "result": {"type": "errored", "error": {
            "type": "error", "error": {"type": "invalid_request_error", "message": "bad"}}}},
        {"custom_id": "c3", "result": {"type": "canceled"}}]
    batch = {"id": "msgbatch_1", "type": "message_batch", "processing_status": "ended",
             "request_counts": {"processing": 0, "succeeded": 1, "errored": 1, "canceled": 1,
                                "expired": 1},
             "created_at": "2026-12-27T00:00:00Z", "expires_at": "2026-12-28T00:00:00Z",
             "ended_at": "2026-12-27T01:00:00Z", "cancel_initiated_at": None, "archived_at": None,
             "results_url": "https://api.anthropic.com/v1/messages/batches/msgbatch_1/results"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            sent.update(json.loads(request.content))
        if request.url.path.endswith("/results"):
            return httpx.Response(200, content="".join(json.dumps(r) + "\n" for r in results))
        return httpx.Response(200, json=batch)

    api = pba._AnthropicBatchApi(anthropic.Anthropic(
        api_key="k", http_client=httpx.Client(transport=httpx.MockTransport(handler))))
    entry = pba.batch_entry(helper_family("haiku"), "c0", _request())
    assert api.submit([entry]) == "msgbatch_1" and api.has_ended("msgbatch_1")
    assert sent == {"requests": [entry]} and CUSTOM_ID.match(entry["custom_id"])
    replies = {e["custom_id"]: pba.batch_entry_reply(e["custom_id"], e)
               for e in api.results("msgbatch_1")}
    good = replies.pop("c0")
    assert (good.text, good.tokens_in, good.tokens_out, good.thinking_tokens) == ("Yes.", 9, 3, 2)
    assert all(r.text is None and r.tokens_in == r.tokens_out == 0 for r in replies.values())
    assert "invalid_request_error" in replies["c2"].error


def test_luna_uploads_one_line_per_request_and_names_the_documented_window() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/files"):
            seen["upload"] = request.content.decode()
            return httpx.Response(200, json={"id": "file-1"})
        seen["batch"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "batch_1", "object": "batch", "completion_window": "24h", "created_at": 0,
            "endpoint": "/v1/chat/completions", "input_file_id": "file-1", "status": "validating"})

    api = pba._OpenAiBatchApi(openai.OpenAI(
        api_key="k", http_client=httpx.Client(transport=httpx.MockTransport(handler))))
    entries = [pba.batch_entry(helper_family("luna"), f"c{n}", _request()) for n in range(2)]
    assert api.submit(entries) == "batch_1"
    assert seen["batch"] == {"input_file_id": "file-1", "completion_window": "24h",
                             "endpoint": "/v1/chat/completions"}
    lines = [json.loads(line) for line in seen["upload"].splitlines() if line.startswith("{")]
    assert lines == entries and 'name="purpose"' in seen["upload"]
    assert {line["url"] for line in lines} == {"/v1/chat/completions"}


@pytest.mark.parametrize("limits", ["ANTHROPIC_BATCH_LIMITS", "OPENAI_BATCH_LIMITS"])
@pytest.mark.parametrize("small", [(1, 10**9), (10, 30)])
def test_a_batch_above_the_providers_limit_is_refused_before_it_is_sent(
        monkeypatch, limits, small) -> None:
    assert REQUESTS_PER_BATCH <= getattr(pba, limits)[0]
    monkeypatch.setattr(pba, limits, small)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("a request was sent")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    api = (pba._AnthropicBatchApi(anthropic.Anthropic(api_key="k", http_client=client))
           if limits.startswith("ANTHROPIC") else
           pba._OpenAiBatchApi(openai.OpenAI(api_key="k", http_client=client)))
    with pytest.raises(pba.BatchRejected, match="limit"):
        api.submit([{"custom_id": "c0"}, {"custom_id": "c1"}])


def test_cache_writes_are_read_from_both_providers() -> None:
    message = read_provider_reply(ApiStyle.ANTHROPIC_MESSAGES, "a", 200, {
        "content": [{"type": "text", "text": "x"}], "stop_reason": "end_turn",
        "usage": {"input_tokens": 1, "cache_creation_input_tokens": 5,
                  "cache_read_input_tokens": 7, "output_tokens": 1}})
    assert (message.tokens_in, message.cache_write_tokens, message.cached_tokens) == (13, 5, 7)
    chat = read_provider_reply(ApiStyle.OPENAI_CHAT, "a", 200, {
        "choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 2000, "completion_tokens": 1,
                  "prompt_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 1990}}})
    assert (chat.tokens_in, chat.cache_write_tokens) == (2000, 1990)


@pytest.mark.parametrize("usage", [{"thinking_tokens": 4}, {"cache_write_tokens": 9}])
def test_unplanned_usage_stops_a_live_stage_after_the_reply_is_kept(tmp_path, usage) -> None:
    class Backend:
        family = helper_family("luna")

        def send(self, request: HelperRequest) -> HelperReply:
            return HelperReply(request.call_id, "Yes.", 9, 1, status=200, **usage)

    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    ledger.open_stage("s", 1.0)
    with pytest.raises(UnplannedUsage):
        open_capped_caller(Backend(), ledger, "s", tmp_path / "r.jsonl").ask_all([_request()])
    written = usage.get("cache_write_tokens", 0)
    assert ledger.spent_usd("s") == pytest.approx(((9 + written / 4) * 0.10 + 0.50) / 1e6)
    assert '"Yes."' in (tmp_path / "r.jsonl").read_text()
    with pytest.raises(UnplannedUsage, match="stored replies"):
        open_capped_caller(Backend(), ledger, "s", tmp_path / "r.jsonl")


def test_unplanned_usage_stops_a_batch_stage_after_it_is_settled(tmp_path) -> None:
    class Api:
        def submit(self, entries):
            return "b"

        def has_ended(self, batch_id):
            return True

        def results(self, batch_id):
            return [{"custom_id": "c0", "error": None, "response": {"status_code": 200, "body": {
                "choices": [{"message": {"content": "Yes."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 9, "completion_tokens": 5,
                          "completion_tokens_details": {"reasoning_tokens": 4}}}}}]

    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    ledger.open_stage("s", 1.0)
    caller = open_batch_caller(helper_family("luna"), ledger, "s", tmp_path / "judge", Api())
    with pytest.raises(UnplannedUsage, match="thinking"):
        caller.ask_all([_request()])
    assert json.loads((tmp_path / "judge/batch_0000.json").read_text())["state"] == "collected"
    assert ledger.spent_usd("s") == pytest.approx((9 * 0.05 + 5 * 0.25) / 1e6)


def test_a_provider_that_states_its_bill_may_report_cache_writes() -> None:
    check_planned_usage("x", [HelperReply("a", "x", cache_write_tokens=5, billed_usd=1e-6)])


@pytest.mark.parametrize("key, limit", [("haiku", 100_000), ("luna", 272_000)])
def test_a_prompt_that_could_pass_the_price_limit_is_refused(key, limit) -> None:
    family = helper_family(key)
    for price in (family.live_price, family.batch_price):
        call_bound_usd(price, _request(user="a" * (limit - 200)))
        with pytest.raises(PromptTooLong, match=f"{limit:,}"):
            call_bound_usd(price, _request(user="a" * limit))
    call_bound_usd(TokenPrice(1, 1), _request(user="a" * limit))


def test_haiku_and_luna_are_priced_with_their_own_measured_counts() -> None:
    for key, counts in (("haiku", (1488, 165)), ("luna", (939, 110))):
        tokens = assumed_call_tokens(helper_family(key), HelperRole.JUDGE)
        assert (tokens.tokens_in, tokens.tokens_out) == counts
        assert "measured on 3,000 calls of the pilot" in tokens.basis
    for role in HelperRole:
        for key in ("haiku", "luna"):
            assert "measured" in assumed_call_tokens(helper_family(key), role).basis


@pytest.mark.parametrize("tokens_in, writes, confirmed", [
    (5000, 0, True), (5000, 4990, False), (5000, None, False), (900, 0, False)])
def test_only_a_long_prompt_without_a_write_confirms_lunas_cache_field(
        tokens_in, writes, confirmed) -> None:
    replies = [HelperReply(p.call_id, "21", tokens_in, 1, status=200, cache_write_tokens=writes)
               for p in cache_probes()]
    checks = {c.field: c for c in check_family_facts(helper_family("luna"), PilotReplies(replies))}
    assert checks["provider_fields"].confirmed is confirmed


def test_a_gate_record_does_not_outlive_a_change_of_the_instruction_role() -> None:
    luna = helper_family("luna")
    now, before = (judge_inputs_sha256({}, [], "Answer yes or no.", family)
                   for family in (luna, replace(luna, instruction_role="system")))
    assert now != before
