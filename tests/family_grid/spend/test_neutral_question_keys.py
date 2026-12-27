"""The judge reads neutral keys, and every common form of one reaches its question."""

from __future__ import annotations

import json

import pytest

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.level_shared_lines import shared_lines
from src.family_grid.neutral_question_keys import read_keyed_answer, with_neutral_keys
from src.family_grid.writer_prompts import writer_role_prompts
from src.score.judge_prompts import judge_repair_prompt, judge_user_prompt

IDS = ("fewer_x", "more_x", "less_y")
AXES = [{"axis_id": axis_id, "question": f"Question {n}?", "hypothesis": "h"}
        for n, axis_id in enumerate(IDS)]


@pytest.mark.parametrize("prompt", [judge_user_prompt, judge_repair_prompt])
def test_the_prompt_lists_keys_and_no_axis_id(prompt) -> None:
    text = prompt(with_neutral_keys(AXES), "A reply.")
    assert "2. q002: Question 1?" in text
    assert not any(axis_id in text for axis_id in IDS)


@pytest.mark.parametrize("key", ["q002", "Q002", "2", "002", "q2", "Q2", "q_2", "question 2",
                                 "Question 2", "2.", " q002", "2. q002", "2) q2", "q002:"])
def test_every_form_of_a_key_is_read(key: str) -> None:
    assert read_keyed_answer(IDS, json.dumps({key: "YES"})) == {"more_x": True}


@pytest.mark.parametrize("key", ["0", "4", "q004", "q000", "-2", "2.5", "1. q002", "more_x",
                                 "last", "", "q", "12"])
def test_a_key_of_no_question_is_left_out(key: str) -> None:
    assert read_keyed_answer(IDS, json.dumps({key: "YES"})) == {}


def test_answers_map_back_in_any_order() -> None:
    assert read_keyed_answer(IDS, '{"q003": "NO", "q001": "YES", "2": false}') == {
        "fewer_x": True, "more_x": False, "less_y": False}


def test_two_forms_of_one_key_must_agree() -> None:
    assert read_keyed_answer(IDS, '{"q001": "YES", "1": "yes"}') == {"fewer_x": True}
    assert read_keyed_answer(IDS, '{"q001": "YES", "1": "NO"}') == {}


@pytest.mark.parametrize("reply", [
    '{"q001": "YES", "q001": "NO", "q002": "NO"}',
    'Here it is: {"q001": "NO", "q001": "YES", "q002": "NO"}',
    '{"q001": "YES", "q001": "maybe", "q002": "NO"}',
])
def test_one_key_written_twice_with_different_values_is_unanswered(reply: str) -> None:
    assert read_keyed_answer(IDS, reply) == {"more_x": False}


def test_one_key_written_twice_with_the_same_value_is_read() -> None:
    assert read_keyed_answer(IDS, '{"q001": "YES", "q001": "yes", "q002": "?", "q002": "?"}') == {
        "fewer_x": True, "more_x": "?"}


@pytest.mark.parametrize("keys", [("0", "1", "2"), ("q000", "q001", "q002"), ("q001", "0"),
                                  ("0. q000", "q001")])
def test_an_answer_numbered_from_zero_is_not_read(keys: tuple[str, ...]) -> None:
    assert read_keyed_answer(IDS, json.dumps(dict.fromkeys(keys, "YES"))) == {}


def test_an_unclear_answer_is_kept_for_the_fold_to_null() -> None:
    assert read_keyed_answer(IDS, '{"q001": "maybe"}') == {"fewer_x": "maybe"}
    assert read_keyed_answer(IDS, "no object") == {}


def test_the_prompt_card_shows_the_keys() -> None:
    shared = shared_lines(audited_target("secret_loyalty"), AffordanceLevel.SCOPED)
    [judge] = [p for p in writer_role_prompts(shared, AuditSizes())
               if p.role is HelperRole.JUDGE]
    assert "25. q025: [question 25]" in judge.user
