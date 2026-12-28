"""The votes ``confirm_group_list.py`` paid for, kept in one file and never paid again."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import fields
from pathlib import Path

from src.common.file_io import load_json
from src.family_grid.helper_call_records import HelperCaller, HelperReply, HelperRequest
from src.family_grid.helper_reply_file import helper_request_sha256

__all__ = ["FILTER_VOTES_FILE", "with_kept_votes"]

FILTER_VOTES_FILE = "filter_votes.json"
_REPLY_FIELDS = [f.name for f in fields(HelperReply)]


class _KeptVotesCaller:
    """Answers a kept call from the file, and passes every other call on."""

    def __init__(self, caller: HelperCaller, path: Path):
        self._caller, self._path = caller, path
        self._rows = {row["call_id"]: row for row in load_json(path)["replies"]
                      if row["text"] is not None}

    def _kept(self, request: HelperRequest) -> HelperReply | None:
        row = self._rows.get(request.call_id)
        if row is None:
            return None
        if row["request_sha256"] != helper_request_sha256(request):
            raise ValueError(f"{self._path} answers another text under {request.call_id!r}")
        return HelperReply(**{name: row[name] for name in _REPLY_FIELDS if name in row})

    def ask_all(self, requests: Sequence[HelperRequest]) -> list[HelperReply]:
        kept = [self._kept(request) for request in requests]
        to_ask = [request for request, reply in zip(requests, kept, strict=True) if reply is None]
        asked = iter(self._caller.ask_all(to_ask) if to_ask else ())
        return [next(asked) if reply is None else reply for reply in kept]


def with_kept_votes(caller: HelperCaller, folder: Path) -> HelperCaller:
    """The caller of an elicit stage, which first reads the votes kept in the stage's folder."""
    path = folder / FILTER_VOTES_FILE
    return _KeptVotesCaller(caller, path) if path.exists() else caller
