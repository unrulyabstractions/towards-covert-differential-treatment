"""One HTTP request to a provider, with the key read at call time and kept out of errors."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

import httpx

from src.family_grid.helper_call_records import ApiStyle

__all__ = ["ProviderKeyMissing", "SHORT_READ_SECONDS", "SHORT_REPLY_TOKENS", "open_provider_client",
           "post_to_provider"]

#: Long enough for the Prompter's longest reply without streaming.
_TIMEOUT = httpx.Timeout(600.0, connect=30.0)
#: The largest token cap of a short request. The judge's first call about a reply sends 1,400.
SHORT_REPLY_TOKENS = 1400
#: Seconds a short request may wait for data. Most are answered in 1 to 3 seconds.
SHORT_READ_SECONDS = 90.0
_SHORT_TIMEOUT = httpx.Timeout(600.0, connect=30.0, read=SHORT_READ_SECONDS)
_TOKEN_CAPS = ("max_tokens", "max_completion_tokens", "max_output_tokens")
_PATHS = {ApiStyle.OPENAI_CHAT: "chat/completions", ApiStyle.ANTHROPIC_MESSAGES: "messages"}
_ERROR_CHARACTERS = 300
#: httpx raises these two only while it opens a connection: the name lookup, the TCP connection
#: and the TLS handshake. It writes the request after all three. Every other error may come after
#: the first byte, so it does not belong here.
_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout)


class ProviderKeyMissing(RuntimeError):
    """The environment variable that should hold a provider's key is empty."""


def open_provider_client(max_concurrency: int) -> httpx.Client:
    """A client that threads share, with one connection per call in flight."""
    limits = httpx.Limits(max_connections=max_concurrency,
                          max_keepalive_connections=max_concurrency)
    return httpx.Client(timeout=_TIMEOUT, limits=limits)


def _headers(style: ApiStyle, key: str) -> dict[str, str]:
    if style is ApiStyle.ANTHROPIC_MESSAGES:
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {key}"}


def _failure(message: str, key: str) -> dict[str, Any]:
    return {"error": {"message": message.replace(key, "[key]")[:_ERROR_CHARACTERS]}}


def _unreadable(message: str, key: str) -> dict[str, Any]:
    failure = _failure(message, key)
    failure["error"]["unreadable_body"] = True
    return failure


def _timeout_for(body: Mapping[str, Any]) -> httpx.Timeout:
    """The limits of one request, by its token cap. A body without a cap may wait the longest."""
    cap = next((body[name] for name in _TOKEN_CAPS if body.get(name) is not None), None)
    return _SHORT_TIMEOUT if cap is not None and cap <= SHORT_REPLY_TOKENS else _TIMEOUT


def post_to_provider(client: httpx.Client, style: ApiStyle, base_url: str, key_variable: str,
                     body: Mapping[str, Any]) -> tuple[int | None, dict[str, Any]]:
    """The status and the payload. A connection failure has no status and an ``error``.

    The error says ``never_sent`` when no connection could be opened, and ``unreadable_body`` when
    the body of an HTTP 200 was cut short or is not a JSON object.
    """
    key = os.environ.get(key_variable, "").strip()
    if not key:
        raise ProviderKeyMissing(f"{key_variable} is not set")
    try:
        response = client.post(f"{base_url}/{_PATHS[style]}", json=dict(body),
                               headers=_headers(style, key), timeout=_timeout_for(body))
    except httpx.HTTPError as exc:
        failure = _failure(f"{type(exc).__name__}: {exc}", key)
        if isinstance(exc, _NEVER_SENT):
            failure["error"]["never_sent"] = True
        return None, failure
    if response.status_code in (401, 403):
        return response.status_code, _failure("the provider refused the key or the request", key)
    try:
        payload = response.json()
    except ValueError:
        return response.status_code, _unreadable("the body is not JSON", key)
    if not isinstance(payload, dict):
        return response.status_code, _unreadable("the body is not a JSON object", key)
    if response.status_code != 200:
        return response.status_code, _failure(str(payload.get("error") or payload), key)
    return response.status_code, payload
