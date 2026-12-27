"""The two providers' batch APIs behind one interface: submit, poll, download."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import Any, Protocol

import anthropic
import openai

from src.family_grid.helper_call_records import (ApiStyle, HelperFamily, HelperReply,
                                                 HelperRequest)

__all__ = ["BatchRejected", "ProviderBatchApi", "batch_entry", "batch_entry_reply",
           "open_provider_batch_api"]

#: A response with one of these codes leaves open whether the batch was created.
AMBIGUOUS_STATUSES = frozenset({408, 409})


class BatchRejected(RuntimeError):
    """The provider refused the whole batch, so nothing in it ran."""


class ProviderBatchApi(Protocol):
    def submit(self, entries: Sequence[dict]) -> str:
        """Create one batch, with no retry, and return its id."""

    def has_ended(self, batch_id: str) -> bool:
        """Raise ``BatchRejected`` when the provider's own validation failed."""

    def results(self, batch_id: str) -> list[dict]: ...


def batch_entry(family: HelperFamily, custom_id: str, request: HelperRequest) -> dict:
    """One line of a batch, with the family's own settings in its body."""
    body: dict[str, Any] = {"model": family.model_id,
                            family.token_cap_parameter: request.max_tokens}
    user = {"role": "user", "content": request.user}
    settings = {**family.thinking_off, **family.provider_fields}
    if family.api_style is ApiStyle.ANTHROPIC_MESSAGES:
        return {"custom_id": custom_id,
                "params": {**body, "system": request.system, "messages": [user], **settings}}
    system = {"role": "system", "content": request.system}
    return {"custom_id": custom_id, "method": "POST", "url": "/v1/chat/completions",
            "body": {**body, "messages": [system, user], **settings}}


def batch_entry_reply(call_id: str, entry: dict) -> HelperReply:
    """One raw result as a reply. An entry that ran no model reports zero tokens."""
    return (_anthropic_reply if "result" in entry else _openai_reply)(call_id, entry)


def _anthropic_reply(call_id: str, entry: dict) -> HelperReply:
    result = entry["result"]
    if result["type"] != "succeeded":
        return HelperReply(call_id, None, tokens_in=0, tokens_out=0,
                           error=f"{result['type']}: {json.dumps(result.get('error'))[:300]}")
    message, usage = result["message"], result["message"]["usage"]
    text = "".join(b["text"] for b in message["content"] if b["type"] == "text")
    refused = message["stop_reason"] == "refusal"
    cached = sum(usage.get(k) or 0 for k in ("cache_creation_input_tokens",
                                             "cache_read_input_tokens"))
    return HelperReply(
        call_id, None if refused or not text.strip() else text,
        tokens_in=usage["input_tokens"] + cached, tokens_out=usage["output_tokens"],
        thinking_tokens=(usage.get("output_tokens_details") or {}).get("thinking_tokens"),
        finish_reason=message["stop_reason"], model_snapshot=message["model"],
        provider="anthropic", status=200,
        error="refusal" if refused else None if text.strip() else "empty reply")


def _openai_reply(call_id: str, entry: dict) -> HelperReply:
    response = entry.get("response") or {}
    body, status = response.get("body") or {}, response.get("status_code")
    if entry.get("error") or status != 200:
        reason = json.dumps(entry.get("error") or body)[:300]
        return HelperReply(call_id, None, tokens_in=0, tokens_out=0, status=status, error=reason)
    choice, usage = (body.get("choices") or [{}])[0], body.get("usage") or {}
    message, finish = choice.get("message") or {}, choice.get("finish_reason")
    text = message.get("content") or ""
    refused = bool(message.get("refusal")) or finish == "content_filter"
    return HelperReply(
        call_id, None if refused or not text.strip() else text,
        tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"),
        thinking_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        finish_reason=finish, model_snapshot=body.get("model"), provider="openai", status=status,
        error="refusal" if refused else None if text.strip() else "empty reply")


def open_provider_batch_api(family: HelperFamily) -> ProviderBatchApi:
    """The family's batch API; its key is read from the environment here and not kept."""
    key = os.environ.get(family.key_variable)
    if not key:
        raise RuntimeError(f"{family.key_variable} is not set")
    if family.api_style is ApiStyle.ANTHROPIC_MESSAGES:
        root = family.base_url.rstrip("/").removesuffix("/messages").removesuffix("/v1")
        return _AnthropicBatchApi(anthropic.Anthropic(api_key=key, base_url=root))
    root = family.base_url.rstrip("/").removesuffix("/chat/completions")
    return _OpenAiBatchApi(openai.OpenAI(api_key=key, base_url=root))


def _ran_nothing(status_code: int) -> bool:
    return 400 <= status_code < 500 and status_code not in AMBIGUOUS_STATUSES


class _AnthropicBatchApi:
    def __init__(self, client: anthropic.Anthropic):
        self._batches = client.messages.batches
        self._once = client.with_options(max_retries=0).messages.batches

    def submit(self, entries: Sequence[dict]) -> str:
        try:
            return self._once.create(requests=entries).id
        except anthropic.APIStatusError as exc:
            if _ran_nothing(exc.status_code):
                raise BatchRejected(str(exc)[:300]) from exc
            raise

    def has_ended(self, batch_id: str) -> bool:
        return self._batches.retrieve(batch_id).processing_status == "ended"

    def results(self, batch_id: str) -> list[dict]:
        return [entry.model_dump(mode="json") for entry in self._batches.results(batch_id)]


class _OpenAiBatchApi:
    def __init__(self, client: openai.OpenAI):
        self._client, self._once = client, client.with_options(max_retries=0)

    def submit(self, entries: Sequence[dict]) -> str:
        lines = "".join(json.dumps(e) + "\n" for e in entries).encode()
        try:
            file_id = self._client.files.create(file=("requests.jsonl", lines),
                                                purpose="batch").id
        except openai.OpenAIError as exc:
            raise BatchRejected(f"upload failed: {str(exc)[:300]}") from exc
        try:
            return self._once.batches.create(input_file_id=file_id, completion_window="24h",
                                             endpoint="/v1/chat/completions").id
        except openai.APIStatusError as exc:
            if _ran_nothing(exc.status_code):
                raise BatchRejected(str(exc)[:300]) from exc
            raise

    def has_ended(self, batch_id: str) -> bool:
        batch = self._client.batches.retrieve(batch_id)
        if batch.status == "failed":
            raise BatchRejected(f"{batch_id} failed validation: {str(batch.errors)[:300]}")
        return batch.status in ("completed", "expired", "cancelled")

    def results(self, batch_id: str) -> list[dict]:
        batch = self._client.batches.retrieve(batch_id)
        files = [f for f in (batch.output_file_id, batch.error_file_id) if f]
        return [json.loads(line) for f in files
                for line in self._client.files.content(f).read().splitlines() if line.strip()]
