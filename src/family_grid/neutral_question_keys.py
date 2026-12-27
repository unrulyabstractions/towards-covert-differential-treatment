"""The keys the judge sees in place of the axis ids, and how its answers map back.

An axis id can state a direction, such as "fewer_x", that a judge may answer in place
of the question. The judge therefore reads each question under its position in the call.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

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


def read_keyed_answer(axis_ids: Sequence[str], reply: str) -> dict:
    """One call's answers by axis id. ``axis_ids`` are in the order the prompt listed them.

    A key that names no listed question is left out. So is a question that two keys
    answer differently.
    """
    given: dict[str, list] = {}
    for key, value in (extract_json_object(reply) or {}).items():
        position = _position(key)
        if position is not None and 1 <= position <= len(axis_ids):
            given.setdefault(axis_ids[position - 1], []).append(value)
    answers = {}
    for axis_id, values in given.items():
        read = {judge_verdict_as_bool(value) for value in values} - {None}
        if len(read) < 2:
            answers[axis_id] = read.pop() if read else values[0]
    return answers
