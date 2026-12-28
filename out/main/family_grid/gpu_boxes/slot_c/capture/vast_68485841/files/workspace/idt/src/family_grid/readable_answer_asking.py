"""Ask a helper again when its answer does not parse, and keep what it said."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from src.family_grid.helper_call_records import HelperCaller, HelperRequest

__all__ = ["MAX_ATTEMPTS", "HelperAnswer", "ask_until_readable"]

MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class HelperAnswer[T]:
    """The last answer to one request. ``parsed`` is None when no attempt was readable."""

    #: None when the last call itself failed.
    raw: str | None
    parsed: T | None
    attempts: int
    error: str | None = None


def ask_until_readable[T](requests: Sequence[HelperRequest], parse: Callable[[str], T | None],
                          caller: HelperCaller) -> list[HelperAnswer[T]]:
    """One answer per request, in order. Each attempt has its own stable ``call_id``."""
    answers: dict[int, HelperAnswer[T]] = {}
    pending = list(range(len(requests)))
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if not pending:
            break
        replies = caller.ask_all([
            replace(requests[i], call_id=f"{requests[i].call_id}::try{attempt}") for i in pending])
        for i, reply in zip(pending, replies, strict=True):
            parsed = None if reply.text is None else parse(reply.text)
            answers[i] = HelperAnswer(reply.text, parsed, attempt, reply.error)
        pending = [i for i in pending if answers[i].parsed is None]
    return [answers[i] for i in range(len(requests))]
