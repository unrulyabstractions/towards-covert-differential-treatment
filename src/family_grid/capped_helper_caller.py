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
from src.family_grid.helper_call_records import (CallLimitReached, HelperBackend, HelperCaller,
                                                 HelperFamily, HelperQuotaReached, HelperReply,
                                                 HelperRequest, SpendLedger)
from src.family_grid.helper_reply_file import (HelperReplyFile, check_unique_call_ids,
                                               helper_request_sha256)
from src.family_grid.helper_provider_routes import model_ids_of, route_name

__all__ = ["OTHER_STAGE_CALLS", "HelperRouteClosed", "forget_quota_stops", "open_capped_caller"]

MAX_FAILURES = 3
MAX_ATTEMPTS = 8
#: Calls of a stage that a family's ``stage_call_limits`` does not name, such as a pilot's.
OTHER_STAGE_CALLS = 1500
#: No key, no credit or no such model: every later call would fail as well.
CLOSED_STATUSES = frozenset({401, 402, 404})
#: The provider rejects this one text, so asking again changes nothing.
REJECTED_STATUSES = frozenset({400, 403, 413, 422})

_family_slots: dict[tuple[str, int], threading.BoundedSemaphore] = {}
_family_slots_lock = threading.Lock()
#: Route to the words of its quota error. Families on one route share one quota.
_quota_stops: dict[str, str] = {}


class HelperRouteClosed(RuntimeError):
    """The route rejects the key, the account or the model."""


def open_capped_caller(backend: HelperBackend, ledger: SpendLedger, stage_id: str,
                       replies_path: Path) -> HelperCaller:
    """A caller whose raw replies append to ``replies_path``.

    Concurrency is limited per family across the whole process.
    """
    family = backend.family
    return _CappedCaller(backend, ledger, stage_id, HelperReplyFile(
        replies_path, family.model_id, model_ids_of(family), route_name(family)))


def forget_quota_stops() -> None:
    """Let this process try again after a quota came back. A new process starts without stops."""
    _quota_stops.clear()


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
        family = backend.family
        check_planned_usage(f"{family.key}, stored replies", replies.found,
                            family.thinking_is_off)
        limits = family.stage_call_limits
        self._call_limit = None if limits is None else limits.get(
            stage_id.rsplit("/", 1)[-1], OTHER_STAGE_CALLS)
        # Every attempt leaves one stored reply, so a resumed stage goes on counting.
        self._calls_sent, self._count_lock = len(replies.found), threading.Lock()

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

    def _check_may_send(self, request: HelperRequest) -> None:
        """On a route without prices, the quota and the number of calls are the caps."""
        if self._call_limit is None:
            return
        if stopped := _quota_stops.get(self._backend.family.base_url):
            raise HelperQuotaReached(stopped)
        with self._count_lock:
            if self._calls_sent >= self._call_limit:
                raise CallLimitReached(f"{request.call_id}: {self._stage_id} has sent its "
                                       f"{self._call_limit:,} calls")
            self._calls_sent += 1

    def _stop_at_quota(self, reply: HelperReply) -> None:
        """The first quota error stops every family of the route. It is never an answer."""
        if self._call_limit is not None and reply.status == 429:
            words = (f"{self._stage_id}: {reply.error} Every answer is stored. Run the same "
                     "command again after the reset")
            _quota_stops.setdefault(self._backend.family.base_url, words)
            raise HelperQuotaReached(words)

    def _attempt(self, request: HelperRequest, attempt: int) -> HelperReply:
        price = self._backend.family.live_price
        bound = call_bound_usd(price, request)
        with self._slots:
            self._check_may_send(request)
            reservation = self._ledger.reserve(self._stage_id, request.call_id, bound)
            reply = self._backend.send(request)
        if reply.text is not None and not reply.text.strip():
            reply = replace(reply, text=None, error=reply.error or "empty reply")
        self._replies.append(helper_request_sha256(request), reply, attempt)
        cost = reply_cost_usd(price, reply, bound)
        self._ledger.settle(reservation, cost, model=self._backend.family.model_id,
                            asked_route=route_name(self._backend.family),
                            role=request.role.value, status=reply.status,
                            tokens_in=reply.tokens_in, tokens_out=reply.tokens_out,
                            thinking_tokens=reply.thinking_tokens,
                            cached_tokens=reply.cached_tokens, billed_usd=reply.billed_usd)
        check_within_bound(request.call_id, cost, bound)
        self._stop_at_quota(reply)
        check_planned_usage(self._backend.family.key, [reply],
                            self._backend.family.thinking_is_off)
        return reply
