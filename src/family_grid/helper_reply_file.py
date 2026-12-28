"""The raw helper replies of one stage, on disk, so that no answer is paid for twice."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Sequence
from dataclasses import asdict, fields
from pathlib import Path

from src.family_grid.helper_call_records import HelperReply, HelperRequest

__all__ = ["HelperReplyFile", "check_unique_call_ids", "helper_request_sha256"]

_REPLY_FIELDS = [f.name for f in fields(HelperReply)]


def helper_request_sha256(request: HelperRequest) -> str:
    """A hash of everything the helper reads, and of the token cap."""
    parts = [request.system, request.user, request.max_tokens]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def check_unique_call_ids(requests: Sequence[HelperRequest]) -> None:
    if len({r.call_id for r in requests}) != len(requests):
        raise ValueError("two requests of one call share a call_id")


class HelperReplyFile:
    """An append-only jsonl file. A line cut off by a crash is dropped on opening."""

    def __init__(self, path: Path):
        self._path, self._lock = path, threading.Lock()
        self._answers: dict[str, tuple[str, HelperReply]] = {}
        #: Every reply an earlier run left here, answered or failed.
        self.found: list[HelperReply] = []
        path.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes() if path.exists() else b""
        complete = data[:data.rfind(b"\n") + 1]
        if complete != data:
            with path.open("r+b") as fh:
                fh.truncate(len(complete))
        for line in complete.splitlines():
            row = json.loads(line)
            reply = HelperReply(**{k: row[k] for k in _REPLY_FIELDS if k in row})
            self.found.append(reply)
            self._keep(row["request_sha256"], reply)

    def _keep(self, sha256: str, reply: HelperReply) -> None:
        if reply.text is not None:
            self._answers.setdefault(reply.call_id, (sha256, reply))

    def append(self, sha256: str, reply: HelperReply, attempt: int) -> None:
        """Write one attempt, answered or failed."""
        row = {**asdict(reply), "request_sha256": sha256, "attempt": attempt,
               "saved_at": time.time()}
        with self._lock:
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            self._keep(sha256, reply)

    def answer(self, request: HelperRequest) -> HelperReply | None:
        """The stored answer; raise when it answered a different text."""
        sha256, reply = self._answers.get(request.call_id, (None, None))
        if reply is not None and sha256 != helper_request_sha256(request):
            raise ValueError(f"{self._path} answers another text under {request.call_id!r}")
        return reply
