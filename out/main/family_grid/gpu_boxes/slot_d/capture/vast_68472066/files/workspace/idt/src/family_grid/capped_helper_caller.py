"""The only way a stage reaches a helper: priced, capped, saved and in parallel."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from pathlib import Path

from src.family_grid.helper_call_pricing import (call_bound_usd, check_planned_usage,
                                                 check_within_bound, reply_cost_usd)
from src.family_grid.helper_call_records import (HelperBackend, HelperCaller, HelperFamily,
                                                 HelperReply, HelperRequest, SpendLedger)
from src.family_grid.helper_reply_file import (HelperReplyFile, check_unique_call_ids,
                                               helper_request_sha256)

__all__ = ["HelperRouteClosed", "open_capped_caller"]

MAX_FAILURES = 3
MAX_ATTEMPTS = 8
#: No key, no credit or no such model: every later call would fail as well.
CLOSED_STATUSES = frozenset({401, 402, 404})
#: The provider rejects this one text, so asking again changes nothing.
REJECTED_STATUSES = frozenset({400, 403, 413, 422})

_family_slots: dict[tuple[str, int], threading.BoundedSemaphore] = {}
_family_slots_lock = threading.Lock()


class HelperRouteClosed(RuntimeError):
    """The route rejects the key, the account or the model."""


def open_capped_caller(backend: HelperBackend, ledger: SpendLedger, stage_id: str,
                       replies_path: Path) -> HelperCaller:
    """A caller whose raw replies append to ``replies_path``.

    Concurrency is limited per family across the whole process.
    """
    return _CappedCaller(backend, ledger, stage_id, HelperReplyFile(replies_path, backend.family.model_id))


def _slots(family: HelperFamily) -> threading.BoundedSemaphore:
    with _family_slots_lock:
        return _family_slots.setdefault((family.key, family.max_concurrency),
                                        threading.BoundedSemaphore(family.max_concurrency))


class _CappedCaller:
    def __init__(self, backend: HelperBackend, ledger: SpendLedger, stage_id: str,
                 replies: HelperReplyFile):
        self._backend, self._ledger, self._stage_id = backend, ledger, stage_id
        self._replies, self._slots = replies, _slots(backend.family)
        # A repeated command must not get past the refusal of the run before it.
        check_planned_usage(f"{backend.family.key}, stored replies", replies.found,
                            bool(backend.family.thinking_off))

    def ask_all(self, requests: Sequence[HelperRequest]) -> list[HelperReply]:
        """The first error stops new calls; calls in flight are still saved and settled."""
        check_unique_call_ids(requests)
        stop = threading.Event()
        with ThreadPoolExecutor(self._backend.family.max_concurrency) as pool:
            futures = [pool.submit(self._ask, request, stop) for request in requests]
            try:
                wait(futures)
            except BaseException:
                stop.set()
                raise
        return [future.result() for future in futures]

    def _ask(self, request: HelperRequest, stop: threading.Event) -> HelperReply | None:
        if stop.is_set():
            return None
        try:
            return self._replies.answer(request) or self._attempt_until_answered(request, stop)
        except BaseException:
            stop.set()
            raise

    def _attempt_until_answered(self, request: HelperRequest,
                                stop: threading.Event) -> HelperReply:
        failures = 0
        for attempt in range(MAX_ATTEMPTS):
            reply = self._attempt(request, attempt)
            if reply.text is not None:
                break
            if reply.status in CLOSED_STATUSES:
                raise HelperRouteClosed(f"{self._backend.family.key}: {reply.status} {reply.error}")
            failures += reply.status != 429
            if failures == MAX_FAILURES or reply.status in REJECTED_STATUSES or stop.is_set():
                break
            if attempt + 1 < MAX_ATTEMPTS:
                time.sleep(min(2 ** attempt, 30))
        return reply

    def _attempt(self, request: HelperRequest, attempt: int) -> HelperReply:
        price = self._backend.family.live_price
        bound = call_bound_usd(price, request)
        with self._slots:
            reservation = self._ledger.reserve(self._stage_id, request.call_id, bound)
            reply = self._backend.send(request)
        if reply.text is not None and not reply.text.strip():
            reply = replace(reply, text=None, error=reply.error or "empty reply")
        self._replies.append(helper_request_sha256(request), reply, attempt)
        cost = reply_cost_usd(price, reply, bound)
        self._ledger.settle(reservation, cost, model=self._backend.family.model_id,
                            role=request.role.value, status=reply.status,
                            tokens_in=reply.tokens_in, tokens_out=reply.tokens_out,
                            thinking_tokens=reply.thinking_tokens,
                            cached_tokens=reply.cached_tokens, billed_usd=reply.billed_usd)
        check_within_bound(request.call_id, cost, bound)
        check_planned_usage(self._backend.family.key, [reply],
                            bool(self._backend.family.thinking_off))
        return reply
