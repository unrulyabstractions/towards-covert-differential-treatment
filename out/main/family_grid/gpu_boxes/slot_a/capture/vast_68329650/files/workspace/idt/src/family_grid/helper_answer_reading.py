"""Reads the JSON object a helper was asked for."""

from __future__ import annotations

from src.common.json_block_parser import extract_json_object
from src.family_grid.helper_call_records import HelperReply

__all__ = ["HelperAnswerUnusable", "read_json_answer"]


class HelperAnswerUnusable(RuntimeError):
    """A helper's calls failed, or its answers stayed unusable after every attempt."""


def read_json_answer(reply: HelperReply) -> dict:
    """The JSON object in a reply, or an empty one when the text holds none.

    A failed call raises, so that a resumed stage asks the same ``call_id`` again.
    """
    if reply.text is None:
        raise HelperAnswerUnusable(f"{reply.call_id} failed: {reply.error}")
    parsed = extract_json_object(reply.text)
    return parsed if isinstance(parsed, dict) else {}
