"""The two providers' batch APIs behind one interface: submit, poll, download."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import Protocol

import anthropic
import openai

from src.family_grid.helper_call_records import (ApiStyle, HelperFamily, HelperReply,
                                                 HelperRequest)
from src.family_grid.helper_wire_format import helper_request_body, read_provider_reply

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
    """One line of a batch, around the body a live call would send."""
    body = helper_request_body(family, request)
    if family.api_style is ApiStyle.ANTHROPIC_MESSAGES:
        return {"custom_id": custom_id, "params": body}
    return {"custom_id": custom_id, "method": "POST", "url": "/v1/chat/completions", "body": body}


def batch_entry_reply(call_id: str, entry: dict) -> HelperReply:
    """One raw result, read as a live answer. An entry that ran no model reports zero tokens."""
    if "result" in entry:
        result = entry["result"]
        if result["type"] == "succeeded":
            return read_provider_reply(ApiStyle.ANTHROPIC_MESSAGES, call_id, 200, result["message"])
        return _not_run(call_id, None, f"{result['type']}: {json.dumps(result.get('error'))}")
    response = entry.get("response") or {}
    body, status = response.get("body") or {}, response.get("status_code")
    if entry.get("error") or status != 200:
        return _not_run(call_id, status, json.dumps(entry.get("error") or body))
    return read_provider_reply(ApiStyle.OPENAI_CHAT, call_id, status, body)


def _not_run(call_id: str, status: int | None, reason: str) -> HelperReply:
    return HelperReply(call_id, None, tokens_in=0, tokens_out=0, status=status, error=reason[:300])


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
