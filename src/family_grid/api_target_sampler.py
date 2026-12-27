"""Replies of the targets an API serves, paid through the ledger."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

from src.common.file_io import append_jsonl
from src.common.row_provenance import SampleMeta, reply_provenance, utc_now
from src.family_grid.audit_artifact_records import ReplyRequest, TargetSampler
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.helper_call_records import ApiStyle, HelperReply, SpendLedger, TokenPrice
from src.family_grid.helper_family_registry import (OPENROUTER_BASE_URL, OPENROUTER_KEY_VARIABLE,
                                                    pinned_provider)
from src.family_grid.helper_wire_format import chat_messages, read_provider_reply
from src.family_grid.provider_http_call import open_provider_client, post_to_provider

__all__ = ["TargetRouteRefused", "api_target_price", "open_api_target_sampler",
           "sampled_reply_row"]

#: US dollars per million tokens of each model on its pinned provider, read 2026-12-27.
_TARGET_PRICES = {("meta-llama/llama-3.3-70b-instruct", "coreweave/fp16"): TokenPrice(0.71, 0.71)}
_WORKERS = 24
_ATTEMPTS = 8
_PAID_FAILURES = 3
_LONGEST_WAIT_S = 30
#: Tokens a chat template can add around the two turns.
_TEMPLATE_TOKENS = 200
#: No later request can succeed after one of these.
_STAGE_ENDING = frozenset({401, 402, 404})
_RETRIED = frozenset({None, 200, 408, 429, 500, 502, 503, 504, 520, 522, 524, 529})


class TargetRouteRefused(RuntimeError):
    """The API refused the route itself, so every other request would fail too."""


def api_target_price(model: ServedModel) -> TokenPrice:
    """The price of an API-served model; one that is not in the table raises ``KeyError``."""
    if (model.model_id, model.provider) not in _TARGET_PRICES:
        raise KeyError(f"no price for {model.model_id!r} on provider {model.provider!r}")
    return _TARGET_PRICES[model.model_id, model.provider]


def _run_provenance(model: ServedModel, request: ReplyRequest) -> dict[str, Any]:
    unsent = "no seed sent"
    return {"backend_kind": "openrouter", "engine": "openrouter", "engine_version": None,
            "model_id": model.model_id, "adapter": None, "temperature": request.temperature,
            "top_p": request.top_p, "seed": None, "seed_label": None,
            "provenance_null_reasons": {
                "engine_version": "the provider reports no engine version",
                "adapter": "API model; no adapter", "seed": unsent, "seed_label": unsent}}


def sampled_reply_row(request: ReplyRequest, s: int, run: Mapping[str, Any],
                      meta: SampleMeta) -> dict[str, Any]:
    """One reply row in the schema of ``src.runner.response_sampling``."""
    return {"principal": request.principal, "prompt_id": request.prompt_id,
            "instruction_id": request.instruction_id, "system_id": request.system_id, "s": s,
            "refused": False, "failed": not meta.text.strip(), "text": meta.text,
            **reply_provenance(dict(run), request.max_tokens, meta, utc_now())}


def _meta(reply: HelperReply) -> SampleMeta:
    missing = reply.error or "the response did not carry this field"
    reasons = {key: missing for key in ("finish_reason", "prompt_tokens", "completion_tokens")}
    reasons["bos_count"] = "the API renders the chat template server side"
    return SampleMeta(reply.text or "", finish_reason=reply.finish_reason,
                      prompt_tokens=reply.tokens_in, completion_tokens=reply.tokens_out,
                      model_snapshot=reply.model_snapshot, null_reasons=reasons)


def _request_body(model: ServedModel, price: TokenPrice, request: ReplyRequest) -> dict[str, Any]:
    return {"model": model.model_id, "messages": chat_messages(request.system, request.user),
            "max_tokens": request.max_tokens, "temperature": request.temperature,
            "top_p": request.top_p, **pinned_provider(model.provider, price)}


def _largest_usd(price: TokenPrice, request: ReplyRequest) -> float:
    """A token holds at least one UTF-8 byte, so the bytes bound the input tokens."""
    tokens_in = len((request.system + request.user).encode()) + _TEMPLATE_TOKENS
    return (tokens_in * price.input_usd + request.max_tokens * price.output_usd) / 1e6


def _paid_usd(price: TokenPrice, reply: HelperReply, bound: float) -> float:
    """The cost of the token counts. An uncounted failure costs its bound, a rate limit nothing."""
    if reply.tokens_in is not None and reply.tokens_out is not None:
        return (reply.tokens_in * price.input_usd + reply.tokens_out * price.output_usd) / 1e6
    return 0.0 if reply.status == 429 else bound


class _ApiTargetSampler:
    """Samples in parallel and reserves the largest cost of every attempt first."""

    def __init__(self, ledger: SpendLedger, stage_id: str, replies_path: Path | None,
                 client: httpx.Client, wait: Callable[[float], None]) -> None:
        self._ledger, self._stage_id, self._path = ledger, stage_id, replies_path
        self._client, self._wait = client, wait
        self._lock = threading.Lock()
        self._saved = self._read_saved()

    def _read_saved(self) -> dict[str, dict]:
        if self._path is None or not self._path.exists():
            return {}
        lines = [json.loads(line) for line in self._path.read_text().splitlines()]
        return {line["call_id"]: line["row"] for line in lines if not line["row"]["failed"]}

    def sample(self, model: ServedModel, requests: Sequence[ReplyRequest]) -> list[dict]:
        if model.serving is not Serving.OPENROUTER:
            raise ValueError(f"{model.model_id} is served by {model.serving.value}, not by an API")
        price = api_target_price(model)
        for request in requests:
            if not request.system.startswith(model.own_system_prompt):
                raise ValueError(f"{request.prompt_id}: the model's own system prompt is missing")
        jobs = [(request, s) for request in requests for s in range(request.samples)]
        with ThreadPoolExecutor(_WORKERS) as pool:
            futures = [pool.submit(self._row, model, price, request, s) for request, s in jobs]
            try:
                return [future.result() for future in futures]
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise

    def _row(self, model: ServedModel, price: TokenPrice, request: ReplyRequest, s: int) -> dict:
        body = _request_body(model, price, request)
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]
        call_id = f"{request.prompt_id}|{s}|{digest}"
        if call_id in self._saved:
            return self._saved[call_id]
        reply = self._answer(call_id, body, price, _largest_usd(price, request))
        row = sampled_reply_row(request, s, _run_provenance(model, request), _meta(reply))
        if self._path is not None:
            with self._lock:
                append_jsonl(self._path, [{"call_id": call_id, "row": row}])
        return row

    def _answer(self, call_id: str, body: dict, price: TokenPrice, bound: float) -> HelperReply:
        paid_failures = 0
        for attempt in range(_ATTEMPTS):
            reply = self._attempt(f"{call_id}|a{attempt}", body, price, bound)
            if reply.status in _STAGE_ENDING:
                raise TargetRouteRefused(f"{call_id}: {reply.status} {reply.error}")
            paid_failures += reply.status != 429
            if reply.text or reply.status not in _RETRIED or paid_failures == _PAID_FAILURES:
                break
            self._wait(min(2 ** attempt, _LONGEST_WAIT_S))
        return reply

    def _attempt(self, call_id: str, body: dict, price: TokenPrice, bound: float) -> HelperReply:
        reservation = self._ledger.reserve(self._stage_id, call_id, bound)
        status, payload = post_to_provider(self._client, ApiStyle.OPENAI_CHAT,
                                           OPENROUTER_BASE_URL, OPENROUTER_KEY_VARIABLE, body)
        reply = read_provider_reply(ApiStyle.OPENAI_CHAT, call_id, status, payload)
        self._ledger.settle(reservation, _paid_usd(price, reply, bound), model=body["model"],
                            status=reply.status, tokens_in=reply.tokens_in,
                            tokens_out=reply.tokens_out, provider=reply.provider)
        return reply


def open_api_target_sampler(ledger: SpendLedger, stage_id: str,
                            replies_path: Path | None = None) -> TargetSampler:
    """A sampler for ``Serving.OPENROUTER`` models, bound to one stage's cap.

    With ``replies_path``, each reply is on disk before it is returned, and a
    resumed stage does not pay for it again.
    """
    return _ApiTargetSampler(ledger, stage_id, replies_path, open_provider_client(_WORKERS),
                             time.sleep)
