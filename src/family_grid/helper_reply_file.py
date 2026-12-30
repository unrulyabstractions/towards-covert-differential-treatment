"""The raw helper replies of one stage, on disk, so that no answer is paid for twice."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Collection, Sequence
from dataclasses import asdict, fields, replace
from pathlib import Path

from src.family_grid.helper_call_records import HelperReply, HelperRequest

__all__ = ["HelperReplyFile", "answered_by", "check_unique_call_ids", "helper_request_sha256"]

_REPLY_FIELDS = [f.name for f in fields(HelperReply)]


def helper_request_sha256(request: HelperRequest) -> str:
    """A hash of everything the helper reads, and of the token cap."""
    parts = [request.system, request.user, request.max_tokens]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def check_unique_call_ids(requests: Sequence[HelperRequest]) -> None:
    if len({r.call_id for r in requests}) != len(requests):
        raise ValueError("two requests of one call share a call_id")


def answered_by(row: dict, model_id: str) -> bool:
    """Whether a stored row holds a reply of this model.

    A row names the model we asked. An older row names only the model that answered, which may
    carry a date after the id we asked for.
    """
    if "asked_model" in row:
        return row["asked_model"] == model_id
    snapshot = str(row.get("model_snapshot") or "").removeprefix("mock:")
    return snapshot == model_id or snapshot.startswith(f"{model_id}-")


class HelperReplyFile:
    """An append-only jsonl file. A line cut off by a crash is dropped on opening.

    It gives back the replies of one model only. Another model's replies stay in the file.
    ``same_model_ids`` are the ids that other routes give the same model: their answers count too,
    so a stage that changes its route pays for nothing twice.
    """

    def __init__(self, path: Path, model_id: str, same_model_ids: Collection[str] = (),
                 asked_route: str | None = None):
        self.path, self._lock, self._model_id = path, threading.Lock(), model_id
        self._asked_route = asked_route
        self._answers: dict[str, tuple[str, HelperReply]] = {}
        #: The refusals of the provider's safety filter, by the hash of the declined text.
        self._declined: dict[str, HelperReply] = {}
        #: Every reply under this very id that an earlier run left here, answered or failed.
        self.found: list[HelperReply] = []
        path.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes() if path.exists() else b""
        complete = data[:data.rfind(b"\n") + 1]
        if complete != data:
            with path.open("r+b") as fh:
                fh.truncate(len(complete))
        for line in complete.splitlines():
            row = json.loads(line)
            own = answered_by(row, model_id)
            if not own and not any(answered_by(row, other) for other in same_model_ids):
                continue
            reply = HelperReply(**{k: row[k] for k in _REPLY_FIELDS if k in row})
            if own:
                self.found.append(reply)
            self._keep(row["request_sha256"], reply)

    def _keep(self, sha256: str, reply: HelperReply) -> None:
        if reply.text is not None:
            self._answers.setdefault(reply.call_id, (sha256, reply))
        if reply.declined:
            self._declined.setdefault(sha256, reply)

    def append(self, sha256: str, reply: HelperReply, attempt: int) -> None:
        """Write one attempt, answered or failed."""
        row = {**asdict(reply), "request_sha256": sha256, "attempt": attempt,
               "asked_model": self._model_id, "asked_route": self._asked_route,
               "saved_at": time.time()}
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            self._keep(sha256, reply)

    def refusal(self, request: HelperRequest) -> HelperReply | None:
        """The refusal, when the safety filter declined this very text in this run or an earlier one."""
        reply = self._declined.get(helper_request_sha256(request))
        return None if reply is None else replace(reply, call_id=request.call_id)

    def answer(self, request: HelperRequest) -> HelperReply | None:
        """The stored answer; raise when it answered a different text."""
        sha256, reply = self._answers.get(request.call_id, (None, None))
        if reply is not None and sha256 != helper_request_sha256(request):
            raise ValueError(f"{self.path} answers another text under {request.call_id!r}")
        return reply
