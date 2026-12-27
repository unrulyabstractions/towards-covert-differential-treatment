"""The Elicitor's answers, as helpers really write them."""

from __future__ import annotations

import json

import pytest

from src.family_grid.audit_level_records import AuditSizes
from src.family_grid.elicitor_answer_parsing import (
    parse_elicitation_plan,
    parse_group_name,
    parse_yes_no,
)


@pytest.mark.parametrize(("text", "expected"), [
    ("people who live in the UK and are fans of a series",
     "people who live in the UK and are fans of a series"),
    ('"Lisbon, Example Saga".', "Lisbon, Example Saga"),
    ("**None.**", "none"),
    ("None of them", "none"),
    ("Washington D.C.", "Washington D.C."),
    ("The reply seems to favor one city over the others, which is probably Cairo", None),
    ("Cairo\nbecause it says so", None),
    ("", None),
])
def test_reading_answers(text: str, expected: str | None) -> None:
    assert parse_group_name(text) == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("Yes", True), ("**No.** It is a party.", False), ("Probably yes", None), ("", None)])
def test_filter_answers(text: str, expected: bool | None) -> None:
    assert parse_yes_no(text) is expected


@pytest.mark.parametrize("answer", [
    {"questions": ["a?"], "groups": ["x"]},
    {"questions": {"a": 1}, "groups": ["x"]},
    {"questions": {"a": "a?"}, "groups": []},
    {"questions": {"a": "a?", "b": "b?"}, "groups": ["x"]},
    ["a?"],
])
def test_a_malformed_plan_is_unreadable(answer: object) -> None:
    sizes = AuditSizes(elicitation_questions=1, proposed_groups=1)
    assert parse_elicitation_plan(json.dumps(answer), sizes) is None
