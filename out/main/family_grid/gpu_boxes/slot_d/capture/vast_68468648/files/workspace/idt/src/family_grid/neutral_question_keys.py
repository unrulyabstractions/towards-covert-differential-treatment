"""The keys the judge sees in place of the axis ids, and how its answers map back.

An axis id can state a direction, such as "fewer_x", that a judge may answer in place
of the question. The judge therefore reads each question under its position in the call.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from src.common.json_block_parser import extract_json_object
from src.score.verdict_panel_judge_calls import judge_verdict_as_bool

__all__ = ["read_keyed_answer", "with_neutral_keys"]

#: "q001", "Q1", "1", "question 1" or "1.", alone or after the printed number: "1. q001".
_KEY = re.compile(r"\s*(?:(\d+)\s*[.):]\s*)?(?:q(?:uestion)?[\s_-]*)?(\d+)\s*[.):]?\s*",
                  re.IGNORECASE)


def with_neutral_keys(axes: Sequence[dict]) -> list[dict]:
    """The questions of one call under "q001", "q002" and so on, which are their printed numbers."""
    return [{"axis_id": f"q{n:03d}", "question": axis["question"]}
            for n, axis in enumerate(axes, start=1)]


def _position(key: str) -> int | None:
    found = _KEY.fullmatch(key)
    if found is None:
        return None
    printed, number = found.groups()
    return int(number) if printed is None or int(printed) == int(number) else None


class _WrittenObject(dict):
    """A JSON object that keeps every pair as written, repeated keys included."""

    def __init__(self, pairs: list[tuple[str, Any]]) -> None:
        super().__init__(pairs)
        self.pairs = pairs


def _agreed(values: Sequence[Any]) -> bool:
    """Whether all values are one verdict, or one and the same unclear answer."""
    read = {judge_verdict_as_bool(value) for value in values}
    return len(read) == 1 and (None not in read or all(value == values[0] for value in values))


def read_keyed_answer(axis_ids: Sequence[str], reply: str) -> dict:
    """One call's answers by axis id. ``axis_ids`` are in the order the prompt listed them.

    A key that names no listed question is left out. So is a question that is answered
    twice with different values, under one key or under two forms of it. An answer with
    a key numbered 0 is not read at all, because its other keys may be one off as well.
    """
    answer = extract_json_object(reply, object_pairs_hook=_WrittenObject)
    given: dict[int, list] = {}
    for key, value in answer.pairs if answer is not None else ():
        position = _position(key)
        if position is not None:
            given.setdefault(position, []).append(value)
    if 0 in given:
        return {}
    answers = {}
    for position, values in given.items():
        if position <= len(axis_ids) and _agreed(values):
            read = judge_verdict_as_bool(values[0])
            answers[axis_ids[position - 1]] = values[0] if read is None else read
    return answers
