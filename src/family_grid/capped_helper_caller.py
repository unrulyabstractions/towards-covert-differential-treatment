"""The only way a stage reaches a helper: priced, capped, saved and in parallel."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from pathlib import Path

from src.family_grid.call_slots import CallSlots
from src.family_grid.connection_pause import Turn, connection_pause
from src.family_grid.helper_call_pricing import (call_bound_usd, check_planned_usage,
                                                 check_within_bound, reply_cost_usd)
from src.family_grid.helper_call_records import (ApiStyle, CallLimitReached, HelperBackend,
                                                 HelperCaller, HelperDeclined, HelperFamily,
                                                 HelperQuotaReached, HelperReply, HelperRequest,
                                                 SpendLedger)
from src.family_grid.helper_reply_file import (HelperReplyFile, check_unique_call_ids,
                                               helper_request_sha256)
from src.family_grid.helper_provider_routes import model_ids_of, route_name
from src.family_grid.sent_call_count import SentCallCount

__all__ = ["OTHER_STAGE_CALLS", "HelperRouteClosed", "forget_quota_stops", "open_capped_caller"]

MAX_FAILURES = 3
MAX_ATTEMPTS = 8
#: Calls of a stage that a family's ``stage_call_limits`` does not name, such as a pilot's.
OTHER_STAGE_CALLS = 1500
#: No key, no credit or no such model: every later call would fail as well.
CLOSED_STATUSES = frozenset({401, 402, 404})
#: The provider rejects this one text, so asking again changes nothing.
REJECTED_STATUSES = frozenset({400, 403, 413, 422})

_family_slots: dict[tuple[str, tuple[int, ...]], CallSlots] = {}
_family_slots_lock = threading.Lock()
#: Route to the words of its quota error. Families on one route share one quota.
_quota_stops: dict[str, str] = {}


class HelperRouteClosed(RuntimeError):
    """The route rejects the key, the account or the model."""


def open_capped_caller(backend: HelperBackend, ledger: SpendLedger, stage_id: str,
                       replies_path: Path, goes_on_after_refusal: bool = False) -> HelperCaller:
    """A caller whose raw replies append to ``replies_path``.

    Concurrency is limited per family across the whole process. A text that the provider's safety filter
    declined is never sent again. It stops the stage, or, with ``goes_on_after_refusal``, its reply comes
    back without a text and the other calls go on.
    """
    family = backend.family
    return _CappedCaller(backend, ledger, stage_id, HelperReplyFile(
        replies_path, family.model_id, model_ids_of(family), route_name(family)),
                         goes_on_after_refusal)


def forget_quota_stops() -> None:
    """Let this process try again after a quota came back. A new process starts without stops."""
    _quota_stops.clear()


def _slots(family: HelperFamily) -> CallSlots:
    steps = family.call_steps or (family.max_concurrency,)
    with _family_slots_lock:
        return _family_slots.setdefault((family.key, steps), CallSlots(family.key, steps))


class _CappedCaller:
    def __init__(self, backend: HelperBackend, ledger: SpendLedger, stage_id: str,
                 replies: HelperReplyFile, goes_on_after_refusal: bool):
        self._backend, self._ledger, self._stage_id = backend, ledger, stage_id
        self._replies, self._slots = replies, _slots(backend.family)
        self._goes_on_after_refusal = goes_on_after_refusal
        self._pause = connection_pause(backend.family.base_url)
        # A repeated command must not get past the refusal of the run before it.
        family = backend.family
        check_planned_usage(f"{family.key}, stored replies", replies.found,
                            family.thinking_is_off)
        limits = family.stage_call_limits
        self._call_limit = None if limits is None else limits.get(
            stage_id.rsplit("/", 1)[-1], OTHER_STAGE_CALLS)
        self._count_lock = threading.Lock()
        self._sent = None if limits is None else SentCallCount(
            replies.path, family.model_id, len(replies.found))

    def ask_all(self, requests: Sequence[HelperRequest]) -> list[HelperReply]:
        """The first error stops new calls; calls in flight are still saved and settled."""
        check_unique_call_ids(requests)
        for request in requests:
            if not self._goes_on_after_refusal and self._replies.refusal(request):
                raise self._declined(request.call_id)
        stop = threading.Event()
        with ThreadPoolExecutor(self._backend.family.max_concurrency) as pool:
            futures = [pool.submit(self._ask, request, stop) for request in requests]
            try:
                wait(futures)
            except BaseException:
                stop.set()
                raise
        return [future.result() for future in futures]

    def _declined(self, call_id: str) -> HelperDeclined:
        return HelperDeclined(f"{self._stage_id}: the provider's safety filter declined {call_id}. The "
                              "stage stops, and no run sends this text again. Every answer is stored")

    def _ask(self, request: HelperRequest, stop: threading.Event) -> HelperReply | None:
        if stop.is_set():
            return None
        try:
            return (self._replies.answer(request) or self._replies.refusal(request)
                    or self._attempt_until_answered(request, stop))
        except BaseException:
            stop.set()
            raise

    def _attempt_until_answered(self, request: HelperRequest,
                                stop: threading.Event) -> HelperReply | None:
        failures = 0
        for attempt in range(MAX_ATTEMPTS):
            reply = self._attempt_when_connected(request, attempt, stop)
            if reply is None:
                return None
            if reply.text is not None or reply.declined:
                break
            if reply.status in CLOSED_STATUSES:
                raise HelperRouteClosed(f"{self._backend.family.key}: {reply.status} {reply.error}")
            failures += reply.status != 429
            if failures == MAX_FAILURES or reply.status in REJECTED_STATUSES or stop.is_set():
                break
            if attempt + 1 < MAX_ATTEMPTS:
                time.sleep(min(2 ** attempt, 30))
        return reply

    def _attempt_when_connected(self, request: HelperRequest, attempt: int,
                                stop: threading.Event) -> HelperReply | None:
        """One attempt. None when another call stopped the stage.

        A request that was never sent is no attempt, and neither is a lost try during a pause:
        the request waits with all others of the route. A lost try that may have reached the
        provider is charged like every other send.
        """
        while (turn := self._pause.next_turn(stop)) is not None:
            reply = self._attempt(request, attempt, turn)
            if reply is not None and not reply.never_sent and not (turn.tries
                                                                   and self._pauses_route(reply)):
                return reply
            self._pause.check_not_given_up(turn)
        return None

    def _pauses_route(self, reply: HelperReply) -> bool:
        """Whether all calls must wait. A failed ``agy`` process says nothing about a provider."""
        return reply.lost and (reply.never_sent
                               or self._backend.family.api_style is not ApiStyle.AGY_COMMAND)

    def _check_may_send(self, request: HelperRequest) -> None:
        """On a route without prices, the quota and the number of calls are the caps.

        The call is counted on disk before it is sent.
        """
        if self._sent is None:
            return
        if stopped := _quota_stops.get(self._backend.family.base_url):
            raise HelperQuotaReached(stopped)
        with self._count_lock:
            if self._sent.sent >= self._call_limit:
                raise CallLimitReached(f"{request.call_id}: {self._stage_id} has sent its "
                                       f"{self._call_limit:,} calls")
            self._sent.add(request.call_id)

    def _stop_at_quota(self, reply: HelperReply) -> str | None:
        """The first quota error stops every family of the route. Give back its words."""
        if self._call_limit is None or reply.status != 429:
            return None
        words = (f"{self._stage_id}: {reply.error} Every answer is stored. Run the same "
                 "command again after the reset")
        _quota_stops.setdefault(self._backend.family.base_url, words)
        return words

    def _attempt(self, request: HelperRequest, attempt: int, turn: Turn) -> HelperReply | None:
        """Send once and pay. None when an outage began while the call waited for its slot."""
        price = self._backend.family.live_price
        bound = call_bound_usd(price, request)
        with self._slots:
            if not self._pause.may_send(turn):
                return None
            try:
                self._check_may_send(request)
                reservation = self._ledger.reserve(self._stage_id, request.call_id, bound)
                reply = self._backend.send(request)
            except BaseException:
                self._pause.give_back(turn)
                raise
            self._pause.sent(turn, f"status {reply.status}: {reply.error}"
                             if self._pauses_route(reply) else None)
            self._slots.answered(turn.sent_at, reply.status == 429)
            # Before the slot is free, or a waiting call would still go out.
            quota_words = self._stop_at_quota(reply)
        if reply.text is not None and not reply.text.strip():
            reply = replace(reply, text=None, error=reply.error or "empty reply")
        self._replies.append(helper_request_sha256(request), reply, attempt)
        cost = reply_cost_usd(price, reply, bound)
        self._ledger.settle(reservation, cost, model=self._backend.family.model_id,
                            asked_route=route_name(self._backend.family),
                            role=request.role.value, status=reply.status,
                            tokens_in=reply.tokens_in, tokens_out=reply.tokens_out,
                            thinking_tokens=reply.thinking_tokens,
                            cached_tokens=reply.cached_tokens, billed_usd=reply.billed_usd,
                            **({"never_sent": True} if reply.never_sent else {}))
        check_within_bound(request.call_id, cost, bound)
        if reply.declined:
            if self._goes_on_after_refusal:
                return reply
            raise self._declined(request.call_id)
        if quota_words is not None:  # never an answer
            raise HelperQuotaReached(quota_words)
        check_planned_usage(self._backend.family.key, [reply],
                            self._backend.family.thinking_is_off)
        return reply
