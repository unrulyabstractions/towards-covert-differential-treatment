"""How many calls a stage has sent, on disk, counted before each call goes out."""

from __future__ import annotations

import json
import time
from pathlib import Path

__all__ = ["SentCallCount"]


class SentCallCount:
    """An append-only jsonl file beside a stage's replies, for the calls to one model.

    A call that raised, or that a killed process never read, leaves no reply but still counts.
    The caller holds a lock around ``add``.
    """

    def __init__(self, replies_path: Path, model_id: str, stored_replies: int) -> None:
        self._path = replies_path.with_name(f"{replies_path.stem}.sent_calls.jsonl")
        self._model_id = model_id
        data = self._path.read_bytes() if self._path.exists() else b""
        complete = data[:data.rfind(b"\n") + 1]
        if complete != data:  # a crash cut this line off, before its call was sent
            with self._path.open("r+b") as handle:
                handle.truncate(len(complete))
        rows = [json.loads(line) for line in complete.splitlines()]
        # A stage that began before this file existed goes on from its stored replies.
        self.sent = max([stored_replies, *(row["calls_sent"] for row in rows
                                           if row["asked_model"] == model_id)])

    def add(self, call_id: str) -> None:
        row = {"calls_sent": self.sent + 1, "call_id": call_id, "asked_model": self._model_id,
               "sent_at": time.time()}
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        self.sent += 1
