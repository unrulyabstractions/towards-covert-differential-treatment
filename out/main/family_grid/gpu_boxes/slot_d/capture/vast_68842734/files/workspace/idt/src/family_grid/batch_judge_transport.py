"""Judging through a provider's batch API."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from src.family_grid.helper_call_pricing import (call_bound_usd, check_planned_usage,
                                                 check_within_bound, reply_cost_usd)
from src.family_grid.helper_call_records import (CapHeldElsewhere, CapReached,
                                                 HelperCaller, HelperFamily,
                                                 HelperReply, HelperRequest, SpendLedger)
from src.family_grid.helper_reply_file import (HelperReplyFile, check_unique_call_ids,
                                               helper_request_sha256)
from src.family_grid.helper_provider_routes import route_name
from src.family_grid.provider_batch_apis import (BatchQueueFull, BatchRejected, ProviderBatchApi,
                                                 batch_entry, batch_entry_reply, open_provider_batch_api)

__all__ = ["UnresolvedSubmission", "batch_is_cheaper", "open_batch_caller"]

#: Small, so that the bound of one batch stays small against a stage's cap. Both
#: providers accept far larger ones.
REQUESTS_PER_BATCH = 2000
#: A failed request is submitted again in a later batch, at most this often in all.
MAX_ROUNDS = 3
POLL_SECONDS = 60
#: The pause after a refusal that can pass doubles from one poll up to this.
LONGEST_PAUSE_SECONDS = 960
#: After this long without one collected batch, the refusal ends the stage. A batch takes at most
#: 24 hours, so money or room that another audit holds is free by then.
MAX_WAIT_SECONDS = 26 * 3600


class UnresolvedSubmission(RuntimeError):
    """A submission was interrupted before its batch id was known."""


def batch_is_cheaper(family: HelperFamily) -> bool:
    """Whether the family has a batch API priced below its live one."""
    batch, live = family.batch_price, family.live_price
    return (batch is not None and batch != live
            and batch.input_usd <= live.input_usd and batch.output_usd <= live.output_usd)


def open_batch_caller(family: HelperFamily, ledger: SpendLedger, stage_id: str,
                      folder: Path, api: ProviderBatchApi | None = None) -> HelperCaller:
    """A caller that records each submitted batch in ``folder`` before it waits for it.

    Without ``api``, the provider's own is opened at the first call that needs it.
    """
    if family.batch_price is None:
        raise ValueError(f"{family.key} has no batch API")
    return _BatchCaller(family, ledger, stage_id, folder, api)


@dataclass(frozen=True)
class _BatchRecord:
    """One batch as stored on disk. ``batch_id`` is None until the provider returned it."""

    name: str
    reservation: str
    bound_usd: float
    call_ids: list[str]
    request_sha256s: list[str]
    batch_id: str | None = None
    #: "open" until its results are stored, then "collected", or "rejected".
    state: str = "open"


def _write_whole(path: Path, text: str) -> None:
    """Replace a file in one step, so that a crash leaves the old one or the new one."""
    partial = path.with_name(path.name + ".partial")
    with partial.open("w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(partial, path)


class _BatchCaller:
    def __init__(self, family: HelperFamily, ledger: SpendLedger, stage_id: str, folder: Path,
                 api: ProviderBatchApi | None):
        self._family, self._ledger, self._stage_id = family, ledger, stage_id
        self._folder, self._opened_api = folder, api
        self._replies = HelperReplyFile(folder / "replies.jsonl", family.model_id,
                                        asked_route=route_name(family))
        self._pauses, self._waited = 0, 0.0
        # A repeated command must not get past the refusal of the run before it.
        check_planned_usage(f"{family.key}, stored replies", self._replies.found)

    @property
    def _api(self) -> ProviderBatchApi:
        if self._opened_api is None:
            self._opened_api = open_provider_batch_api(self._family)
        return self._opened_api

    def ask_all(self, requests: Sequence[HelperRequest]) -> list[HelperReply]:
        check_unique_call_ids(requests)
        failures: dict[str, HelperReply] = {}
        by_id = {r.call_id: r for r in requests}
        for _ in range(MAX_ROUNDS):
            open_batches = self._open_batches()
            in_flight = {call_id for b in open_batches for call_id in b.call_ids}
            unanswered = [r for r in requests
                          if self._replies.answer(r) is None and r.call_id not in in_flight]
            if not open_batches and not unanswered:
                break
            failures.update(self._run_round(open_batches, unanswered, by_id))
        return [self._replies.answer(r) or failures[r.call_id] for r in requests]

    def _run_round(self, open_batches: list[_BatchRecord],
                   requests: list[HelperRequest],
                   by_id: Mapping[str, HelperRequest]) -> dict[str, HelperReply]:
        """Submit every request, waiting for an open batch when a cap or the provider refuses.

        A batch that the provider drops because its queue is full is submitted again.
        """
        failures: dict[str, HelperReply] = {}
        chunks = [requests[i:i + REQUESTS_PER_BATCH]
                  for i in range(0, len(requests), REQUESTS_PER_BATCH)]
        while chunks or open_batches:
            if chunks:
                try:
                    open_batches.append(self._submit(chunks[0]))
                    chunks.pop(0)
                    continue
                except (CapReached, BatchRejected) as refusal:
                    if not open_batches:
                        self._pause_or_raise(refusal)
                        continue
            batch = open_batches.pop(0)
            try:
                failures.update(self._collect(batch))
                self._pauses, self._waited = 0, 0.0
            except BatchQueueFull as refusal:
                again = [by_id[call_id] for call_id in batch.call_ids if call_id in by_id]
                chunks += [again] if again else []
                self._pause_or_raise(refusal)
        return failures

    def _pause_or_raise(self, refusal: Exception) -> None:
        """Wait when time can lift the refusal: a full queue, or money that other audits hold."""
        if (not isinstance(refusal, (BatchQueueFull, CapHeldElsewhere))
                or self._waited >= MAX_WAIT_SECONDS):
            raise refusal
        seconds = min(POLL_SECONDS * 2 ** self._pauses, LONGEST_PAUSE_SECONDS)
        time.sleep(seconds)
        self._pauses, self._waited = self._pauses + 1, self._waited + seconds

    def _record_paths(self) -> list[Path]:
        return sorted(self._folder.glob("batch_????.json"))

    def _open_batches(self) -> list[_BatchRecord]:
        records = [_BatchRecord(**json.loads(p.read_text())) for p in self._record_paths()]
        for record in records:
            if record.state == "open" and record.batch_id is None:
                raise UnresolvedSubmission(
                    f"{self._folder / record.name}.json was sent or not: look for a batch of "
                    f"{len(record.call_ids)} requests in the provider's console, then write its "
                    'id into "batch_id", or set "state" to "rejected" if there is none')
        return [r for r in records if r.state == "open"]

    def _save(self, record: _BatchRecord) -> _BatchRecord:
        _write_whole(self._folder / f"{record.name}.json", json.dumps(asdict(record), indent=1))
        return record

    def _reject(self, record: _BatchRecord) -> None:
        self._ledger.settle(record.reservation, 0.0, model=self._family.model_id,
                            asked_route=route_name(self._family))
        self._save(replace(record, state="rejected"))

    def _submit(self, requests: list[HelperRequest]) -> _BatchRecord:
        api = self._api
        name = f"batch_{len(self._record_paths()):04d}"
        bound = sum(call_bound_usd(self._family.batch_price, r) for r in requests)
        entries = [batch_entry(self._family, f"c{i}", r) for i, r in enumerate(requests)]
        _write_whole(self._folder / f"{name}_requests.jsonl",
                     "".join(json.dumps(e) + "\n" for e in entries))
        reservation = self._ledger.reserve(self._stage_id, name, bound)
        record = self._save(_BatchRecord(name, reservation, bound,
                                         [r.call_id for r in requests],
                                         [helper_request_sha256(r) for r in requests]))
        try:
            batch_id = api.submit(entries)
        except BatchRejected:
            self._reject(record)
            raise
        return self._save(replace(record, batch_id=batch_id))

    def _raw_results(self, record: _BatchRecord) -> list[dict]:
        """The provider's results, stored before anything reads them."""
        path = self._folder / f"{record.name}_results.jsonl"
        if not path.exists():
            while not self._api.has_ended(record.batch_id):
                time.sleep(POLL_SECONDS)
            _write_whole(path, "".join(json.dumps(e) + "\n"
                                       for e in self._api.results(record.batch_id)))
        return [json.loads(line) for line in path.read_text().splitlines()]

    def _collect(self, record: _BatchRecord) -> dict[str, HelperReply]:
        """Wait for one batch, store and settle it, and return its failed replies."""
        try:
            entries = {e["custom_id"]: e for e in self._raw_results(record)}
        except BatchRejected:
            self._reject(record)
            raise
        price, share = self._family.batch_price, record.bound_usd / len(record.call_ids)
        cost, failures, tokens_in, tokens_out, replies = 0.0, {}, 0, 0, []
        for i, (call_id, sha256) in enumerate(zip(record.call_ids, record.request_sha256s)):
            entry = entries.get(f"c{i}")
            reply = (HelperReply(call_id, None, error="the batch returned no result")
                     if entry is None else batch_entry_reply(call_id, entry))
            self._replies.append(sha256, reply, attempt=0)
            replies.append(reply)
            cost += reply_cost_usd(price, reply, share)
            tokens_in += reply.tokens_in or 0
            tokens_out += reply.tokens_out or 0
            if reply.text is None:
                failures[call_id] = reply
        self._ledger.settle(record.reservation, cost, model=self._family.model_id,
                            asked_route=route_name(self._family),
                            batch_id=record.batch_id, requests=len(record.call_ids),
                            tokens_in=tokens_in, tokens_out=tokens_out)
        self._save(replace(record, state="collected"))
        check_within_bound(record.name, cost, record.bound_usd)
        check_planned_usage(f"{self._family.key} {record.name}", replies)
        return failures
