"""A helper request as each provider's JSON body, and each provider's answer as a reply.

Live calls and batch lines use the same two functions, so a family is asked the
same thing either way.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.family_grid.helper_call_records import (ApiStyle, HelperFamily, HelperReply,
                                                 HelperRequest)

__all__ = ["chat_messages", "helper_request_body", "read_provider_reply"]

_REFUSALS = frozenset({"refusal", "content_filter"})
#: The input counts of a message. Cached input is reported apart from the rest.
_MESSAGE_INPUTS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def chat_messages(system: str, user: str, role: str = "system") -> list[dict[str, str]]:
    """The chat turns. An empty system prompt sends no system turn."""
    turns = [{"role": role, "content": system}] if system else []
    return [*turns, {"role": "user", "content": user}]


def helper_request_body(family: HelperFamily, request: HelperRequest) -> dict[str, Any]:
    """The body of one call, with thinking off, the token cap and the provider's own fields.

    No temperature, top_p or top_k is ever sent: Claude Haiku 5.5 accepts none of them.
    """
    body: dict[str, Any] = {"model": family.model_id,
                            family.token_cap_parameter: request.max_tokens}
    if family.api_style is ApiStyle.ANTHROPIC_MESSAGES:
        body["messages"] = chat_messages("", request.user)
        if request.system:
            body["system"] = request.system
    else:
        body["messages"] = chat_messages(request.system, request.user, family.instruction_role)
    return {**body, **family.thinking_off, **family.provider_fields}


def _error_text(error: Any) -> str:
    return str(error.get("message") or error) if isinstance(error, Mapping) else str(error)


def _failed_status(status: int | None, error: Any) -> dict[str, Any]:
    """The status inside the error, for a provider that reports a failure under HTTP 200."""
    code = error.get("code") if isinstance(error, Mapping) else None
    if status == 200 and isinstance(code, int):
        return {"status": code, "error_in_body": True}
    return {"status": status}


def _never_sent(status: int | None, error: Any) -> bool:
    """Only our own HTTP call says so. An answer of a provider always has a status."""
    return status is None and isinstance(error, Mapping) and error.get("never_sent") is True


def _unreadable(status: int | None, error: Any) -> bool:
    """Our own HTTP call says so of an HTTP 200 whose body it could not read."""
    return status == 200 and isinstance(error, Mapping) and error.get("unreadable_body") is True


def _finished(call_id: str, text: str, finish_reason: str | None, refused: bool,
              **facts: Any) -> HelperReply:
    error = ("the model refused" if refused else
             None if text.strip() else f"no visible text (finish_reason={finish_reason!r})")
    return HelperReply(call_id=call_id, text=None if error else text,
                       finish_reason=finish_reason, error=error, **facts)


def _read_message(call_id: str, status: int | None, payload: Mapping[str, Any]) -> HelperReply:
    usage = payload.get("usage") or {}
    text = "".join(block.get("text") or "" for block in payload.get("content") or ()
                   if block.get("type") == "text")
    counts = [usage[key] for key in _MESSAGE_INPUTS if usage.get(key) is not None]
    reason = payload.get("stop_reason")
    return _finished(call_id, text, reason, reason in _REFUSALS,
                     tokens_in=sum(counts) if counts else None,
                     tokens_out=usage.get("output_tokens"),
                     thinking_tokens=(usage.get("output_tokens_details") or {}).get(
                         "thinking_tokens"),
                     cached_tokens=usage.get("cache_read_input_tokens"),
                     cache_write_tokens=usage.get("cache_creation_input_tokens"),
                     model_snapshot=payload.get("model"), provider="anthropic", status=status)


def _read_completion(call_id: str, status: int | None, payload: Mapping[str, Any]) -> HelperReply:
    usage = payload.get("usage") or {}
    prompt = usage.get("prompt_tokens_details") or {}
    choice = (payload.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    facts = {"tokens_in": usage.get("prompt_tokens"), "tokens_out": usage.get("completion_tokens"),
             "thinking_tokens": (usage.get("completion_tokens_details") or {}).get(
                 "reasoning_tokens"),
             "cached_tokens": prompt.get("cached_tokens"),
             "cache_write_tokens": prompt.get("cache_write_tokens"),
             "billed_usd": usage.get("cost"),
             "model_snapshot": payload.get("model"), "provider": payload.get("provider")}
    reason = choice.get("finish_reason")
    if choice.get("error"):
        return HelperReply(call_id=call_id, text=None, finish_reason=reason,
                           error=_error_text(choice["error"]),
                           **_failed_status(status, choice["error"]), **facts)
    return _finished(call_id, message.get("content") or "", reason,
                     bool(message.get("refusal")) or reason in _REFUSALS, status=status, **facts)


def read_provider_reply(style: ApiStyle, call_id: str, status: int | None,
                        payload: Mapping[str, Any]) -> HelperReply:
    """A provider's answer to one call. A refusal and an empty answer are failures."""
    if payload.get("error"):
        return HelperReply(call_id=call_id, text=None,
                           error=_error_text(payload["error"]),
                           never_sent=_never_sent(status, payload["error"]),
                           unreadable_body=_unreadable(status, payload["error"]),
                           **_failed_status(status, payload["error"]))
    reader = _read_message if style is ApiStyle.ANTHROPIC_MESSAGES else _read_completion
    return reader(call_id, status, payload)
