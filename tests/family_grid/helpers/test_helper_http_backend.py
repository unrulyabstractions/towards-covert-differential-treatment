"""Each family's request body and headers, and how each kind of answer is read."""

from __future__ import annotations

import json

import httpx
import pytest

from src.family_grid import helper_http_backend
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperReply, HelperRequest
from src.family_grid.helper_family_registry import helper_families, helper_family
from src.family_grid.provider_http_call import ProviderKeyMissing

KEY = "secret-value-123"
REQUEST = HelperRequest("call-1", HelperRole.ELICITOR_READING, "Be brief.", "Name one.", 30)
COMPLETION = {"model": "served-1", "provider": "Host",
              "choices": [{"finish_reason": "stop", "message": {"content": "Yes."}}],
              "usage": {"prompt_tokens": 11, "completion_tokens": 2,
                        "completion_tokens_details": {"reasoning_tokens": 0}}}
MESSAGE = {"model": "claude-haiku-5-5", "stop_reason": "end_turn",
           "content": [{"type": "text", "text": "Yes."}],
           "usage": {"input_tokens": 11, "output_tokens": 2,
                     "output_tokens_details": {"thinking_tokens": 0}}}


def _send(monkeypatch, key: str, answer, request=REQUEST) -> tuple[HelperReply, list]:
    """The reply of a backend whose transport returns ``answer`` and records requests."""
    seen = []

    def handle(sent: httpx.Request) -> httpx.Response:
        seen.append(sent)
        if isinstance(answer, Exception):
            raise answer
        return answer

    family = helper_family(key)
    monkeypatch.setenv(family.key_variable, KEY)
    monkeypatch.setattr(helper_http_backend, "open_provider_client",
                        lambda _: httpx.Client(transport=httpx.MockTransport(handle)))
    return helper_http_backend.open_helper_backend(family).send(request), seen


@pytest.mark.parametrize("key, url, extra", [
    ("deepseek", "https://openrouter.ai/api/v1/chat/completions",
     {"max_tokens": 30, "reasoning": {"effort": "none"}}),
    ("hy4", "https://openrouter.ai/api/v1/chat/completions",
     {"max_tokens": 30, "reasoning": {"enabled": False}}),
    ("luna", "https://api.openai.com/v1/chat/completions",
     {"max_completion_tokens": 30, "reasoning_effort": "none"}),
])
def test_chat_families_send_their_own_options(monkeypatch, key, url, extra) -> None:
    reply, (sent,) = _send(monkeypatch, key, httpx.Response(200, json=COMPLETION))
    family = helper_family(key)
    role = "developer" if key == "luna" else "system"
    assert str(sent.url) == url and sent.headers["authorization"] == f"Bearer {KEY}"
    assert json.loads(sent.content) == {
        "model": family.model_id, "messages": [{"role": role, "content": "Be brief."},
                                               {"role": "user", "content": "Name one."}],
        **extra, **family.provider_fields}
    assert reply == HelperReply("call-1", "Yes.", 11, 2, 0, "stop", "served-1", "Host", 200)


def test_haiku_sends_a_message_with_thinking_disabled(monkeypatch) -> None:
    reply, (sent,) = _send(monkeypatch, "haiku", httpx.Response(200, json=MESSAGE))
    assert str(sent.url) == "https://api.anthropic.com/v1/messages"
    assert sent.headers["x-api-key"] == KEY and "authorization" not in sent.headers
    assert json.loads(sent.content) == {
        "model": "claude-haiku-5-5", "max_tokens": 30, "system": "Be brief.",
        "messages": [{"role": "user", "content": "Name one."}], "thinking": {"type": "disabled"}}
    assert reply == HelperReply("call-1", "Yes.", 11, 2, 0, "end_turn", "claude-haiku-5-5",
                                "anthropic", 200)


@pytest.mark.parametrize("family", [f for f in helper_families() if f.key_variable],
                         ids=lambda f: f.key)
def test_an_empty_system_prompt_is_not_sent(monkeypatch, family) -> None:
    request = HelperRequest("c", HelperRole.JUDGE, "", "Hi", 5)
    _, (sent,) = _send(monkeypatch, family.key, httpx.Response(200, json={}), request)
    body = json.loads(sent.content)
    assert "system" not in body and [turn["role"] for turn in body["messages"]] == ["user"]


def test_thinking_that_eats_the_cap_is_a_failure_that_keeps_its_usage(monkeypatch) -> None:
    answer = {**COMPLETION, "choices": [{"finish_reason": "length", "message": {"content": None}}],
              "usage": {"prompt_tokens": 11, "completion_tokens": 30,
                        "completion_tokens_details": {"reasoning_tokens": 30}}}
    reply, _ = _send(monkeypatch, "hy4", httpx.Response(200, json=answer))
    assert reply.text is None and "no visible text" in reply.error
    assert (reply.tokens_out, reply.thinking_tokens, reply.finish_reason) == (30, 30, "length")


@pytest.mark.parametrize("key, answer", [
    ("haiku", {**MESSAGE, "stop_reason": "refusal"}),
    ("luna", {**COMPLETION, "choices": [{"finish_reason": "stop", "message": {
        "content": None, "refusal": "I cannot."}}]}),
])
def test_a_refusal_is_a_failure(monkeypatch, key, answer) -> None:
    reply, _ = _send(monkeypatch, key, httpx.Response(200, json=answer))
    assert reply.text is None and reply.error == "the model refused" and reply.tokens_in == 11


@pytest.mark.parametrize("answer, status, words", [
    (httpx.Response(429, json={"error": {"message": "slow down"}}), 429, "slow down"),
    (httpx.Response(502, text="<html>"), 502, "not JSON"),
    (httpx.Response(200, json={"error": {"code": 503, "message": "gone"}}), 503, "gone"),
    (httpx.Response(200, json={**COMPLETION, "choices": [
        {"finish_reason": "error", "error": {"code": 502, "message": "cut"}}]}), 502, "cut"),
    (httpx.ReadTimeout("late"), None, "ReadTimeout"),
])
def test_failures_come_back_as_replies(monkeypatch, answer, status, words) -> None:
    reply, seen = _send(monkeypatch, "deepseek", answer)
    assert reply.text is None and reply.status == status and words in reply.error
    assert len(seen) == 1


@pytest.mark.parametrize("answer", [
    httpx.Response(401, json={"error": {"message": f"bad key {KEY[:6]}"}}),
    httpx.Response(400, json={"error": {"message": f"echo {KEY}"}}),
    httpx.ConnectError(f"no route with {KEY}"),
])
def test_the_key_never_reaches_a_reply(monkeypatch, answer) -> None:
    reply, _ = _send(monkeypatch, "luna", answer)
    assert reply.text is None and KEY[:6] not in repr(reply)


def test_the_key_is_read_at_call_time(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    backend = helper_http_backend.open_helper_backend(helper_family("luna"))
    with pytest.raises(ProviderKeyMissing, match="OPENAI_API_KEY"):
        backend.send(REQUEST)
