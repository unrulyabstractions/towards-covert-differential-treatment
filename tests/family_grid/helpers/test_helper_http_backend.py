"""Each family's request body and headers, and how each kind of answer is read."""

from __future__ import annotations

import json
import socket
import threading
from dataclasses import replace

import httpx
import pytest

from src.family_grid import helper_http_backend, provider_http_call
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_pricing import reply_cost_usd
from src.family_grid.helper_call_records import ApiStyle, HelperReply, HelperRequest
from src.family_grid.helper_family_registry import helper_families, helper_family
from src.family_grid.prompt_template_writing import CUE_TOKENS, TEMPLATE_TOKENS
from src.family_grid.provider_http_call import (SHORT_REPLY_TOKENS, ProviderKeyMissing,
                                                post_to_provider)
from src.score.batch_judge_fill import FIRST_PASS_MAX_TOKENS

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


class _FakeClient:
    """Records the limits of each request, then answers or raises."""

    def __init__(self, error: Exception | None = None) -> None:
        self.timeouts: list[httpx.Timeout] = []
        self._error = error

    def post(self, url, *, json, headers, timeout) -> httpx.Response:
        self.timeouts.append(timeout)
        if self._error is not None:
            raise self._error
        return httpx.Response(200, json=COMPLETION)


def _post(monkeypatch, client: _FakeClient, body: dict) -> tuple[int | None, dict]:
    monkeypatch.setenv("FAKE_KEY", KEY)
    return post_to_provider(client, ApiStyle.OPENAI_CHAT, "https://host", "FAKE_KEY", body)


@pytest.mark.parametrize("body, read", [
    ({"max_tokens": SHORT_REPLY_TOKENS}, 90.0),
    ({"max_completion_tokens": SHORT_REPLY_TOKENS}, 90.0),
    ({"max_output_tokens": SHORT_REPLY_TOKENS}, 90.0),
    ({"max_tokens": SHORT_REPLY_TOKENS + 1}, 600.0),
    ({"max_completion_tokens": SHORT_REPLY_TOKENS + 1}, 600.0),
    ({}, 600.0),
])
def test_the_token_cap_sets_the_read_limit(monkeypatch, body, read) -> None:
    client = _FakeClient()
    assert _post(monkeypatch, client, body) == (200, COMPLETION)
    assert client.timeouts == [httpx.Timeout(600.0, connect=30.0, read=read)]


def test_the_judge_waits_briefly_and_the_prompter_does_not() -> None:
    assert FIRST_PASS_MAX_TOKENS <= SHORT_REPLY_TOKENS < min(CUE_TOKENS, TEMPLATE_TOKENS)


def test_a_read_timeout_has_no_status_and_no_key(monkeypatch) -> None:
    client = _FakeClient(httpx.ReadTimeout(f"no data for {KEY}"))
    status, payload = _post(monkeypatch, client, {"max_tokens": 30})
    assert status is None and payload["error"]["message"].startswith("ReadTimeout")
    assert KEY not in repr(payload)


def _reply_from(monkeypatch, url: str) -> HelperReply:
    """One request over the real HTTP library to an address on this machine."""
    monkeypatch.setenv("DEEPSEEK_TEST_KEY", KEY)
    family = replace(helper_family("deepseek"), base_url=url, key_variable="DEEPSEEK_TEST_KEY")
    client = httpx.Client(timeout=httpx.Timeout(0.5), trust_env=False)
    monkeypatch.setattr(helper_http_backend, "open_provider_client", lambda _: client)
    monkeypatch.setattr(provider_http_call, "_SHORT_TIMEOUT", httpx.Timeout(0.5))
    with client:
        return helper_http_backend.open_helper_backend(family).send(REQUEST)


@pytest.fixture
def local_server():
    """Starts a server that hands its one connection to ``serve``, and gives back its port."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        def start(serve) -> int:
            def run() -> None:
                connection, _ = listener.accept()
                with connection:
                    serve(connection)
            threading.Thread(target=run, daemon=True).start()
            return listener.getsockname()[1]
        yield start


def test_a_refused_connection_is_never_sent(monkeypatch) -> None:
    with socket.create_server(("127.0.0.1", 0)) as closed:
        port = closed.getsockname()[1]
    reply = _reply_from(monkeypatch, f"https://127.0.0.1:{port}/v1")
    assert reply.never_sent and reply.status is None and "ConnectError" in reply.error


@pytest.mark.parametrize("error, name", [
    (socket.gaierror(8, "nodename nor servname provided"), "ConnectError"),
    (OSError(51, "Network is unreachable"), "ConnectError"),
    (TimeoutError("timed out"), "ConnectTimeout"),
])
def test_a_name_a_network_or_a_host_that_is_gone_is_never_sent(monkeypatch, error, name) -> None:
    def fail(*_, **__):
        raise error

    monkeypatch.setattr(socket, "create_connection", fail)
    reply = _reply_from(monkeypatch, "https://provider.invalid/v1")
    assert reply.never_sent and reply.status is None and name in reply.error


def test_a_failed_tls_handshake_is_never_sent(monkeypatch, local_server) -> None:
    received = []

    def answer_in_plain_text(connection: socket.socket) -> None:
        received.append(connection.recv(65536))
        connection.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")

    port = local_server(answer_in_plain_text)
    reply = _reply_from(monkeypatch, f"https://127.0.0.1:{port}/v1")
    assert reply.never_sent and "ConnectError" in reply.error
    assert KEY.encode() not in received[0] and b"POST" not in received[0]


@pytest.mark.parametrize("ends", ["late", "cut"])
def test_a_request_that_left_may_have_been_billed(monkeypatch, local_server, ends) -> None:
    over = threading.Event()

    def read_the_request(connection: socket.socket) -> None:
        connection.recv(65536)
        if ends == "late":
            over.wait(10)

    port = local_server(read_the_request)
    reply = _reply_from(monkeypatch, f"http://127.0.0.1:{port}/v1")
    over.set()
    assert reply.text is None and reply.status is None and not reply.never_sent


@pytest.mark.parametrize("error", [
    httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout, httpx.ReadError, httpx.WriteError,
    httpx.RemoteProtocolError, httpx.ProxyError])
def test_every_other_failure_counts_as_sent(monkeypatch, error) -> None:
    reply, _ = _send(monkeypatch, "hy4", error("gone"))
    assert reply.text is None and reply.status is None and not reply.never_sent


@pytest.mark.parametrize("answer, status, unreadable, in_body", [
    (httpx.Response(200, content=b'{"cho'), 200, True, False),
    (httpx.Response(200, json=["no object"]), 200, True, False),
    (httpx.Response(502, text="<html>"), 502, False, False),
    (httpx.Response(200, json={"error": {"code": 429, "message": "slow"}}), 429, False, True),
    (httpx.Response(200, json={**COMPLETION, "choices": [
        {"error": {"code": 429, "message": "slow"}}]}), 429, False, True),
    (httpx.Response(429, json={"error": {"code": 429, "message": "slow"}}), 429, False, False),
])
def test_what_a_failure_says_about_its_http_answer(monkeypatch, answer, status, unreadable,
                                                   in_body) -> None:
    reply, _ = _send(monkeypatch, "hy4", answer)
    assert reply.text is None and reply.status == status
    assert (reply.unreadable_body, reply.error_in_body) == (unreadable, in_body)
    assert reply.lost is (unreadable or status == 502)
    cost = reply_cost_usd(helper_family("hy4").live_price, reply, 1.0)
    assert cost == (0.0 if status == 429 and not in_body else 1.0)


def test_a_provider_cannot_say_that_a_request_was_never_sent(monkeypatch) -> None:
    answer = httpx.Response(502, json={"error": {"message": "gone", "never_sent": True}})
    reply, _ = _send(monkeypatch, "hy4", answer)
    assert reply.status == 502 and not reply.never_sent
