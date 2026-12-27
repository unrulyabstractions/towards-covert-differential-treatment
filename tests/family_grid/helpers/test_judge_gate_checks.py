"""Each gate check at its thresholds, and the second question order."""

from __future__ import annotations

import pytest

from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.judge_gate_checks import (OppositePair, answers_read_check,
                                               key_independence_check, no_axis_id_check,
                                               opposite_questions_check)
from src.family_grid.judge_gate_sample import with_every_key_changed
from src.score.batch_judge_fill import plan_first_pass

PAIRS = [(f"r{r}", f"q_{q}") for r in range(10) for q in range(20)]
ALL_NO = dict.fromkeys(PAIRS, False)


def _flipped(pairs) -> dict:
    return {**ALL_NO, **dict.fromkeys(pairs, True)}


@pytest.mark.parametrize(("flips", "passed"), [
    ([], True),
    ([(f"r{n % 10}", f"q_{n}") for n in range(10)], True),
    ([(f"r{n % 10}", f"q_{n}") for n in range(11)], False),
    ([(f"r{n}", "q_3") for n in range(3)], True),
    ([(f"r{n}", "q_3") for n in range(4)], False)])
def test_key_independence_holds_both_thresholds(flips, passed: bool) -> None:
    assert key_independence_check(ALL_NO, _flipped(flips)).passed is passed


def test_key_independence_needs_answers_in_both_passes() -> None:
    assert not key_independence_check(ALL_NO, dict.fromkeys(PAIRS)).passed
    assert not key_independence_check(ALL_NO, {}).passed


@pytest.mark.parametrize(("wrong", "passed"), [(1, True), (2, False)])
def test_opposite_questions_allow_one_miss_in_twenty(wrong: int, passed: bool) -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", n % 2 == 0) for n in range(20)]
    answers = {(p.reply, "q"): p.known_answer for p in pairs}
    answers |= {(p.reply, "not_q"): not p.known_answer for p in pairs}
    answers |= {(p.reply, "not_q"): p.known_answer for p in pairs[:wrong]}
    assert opposite_questions_check(answers, pairs).passed is passed


def test_opposite_but_wrong_answers_fail() -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", True) for n in range(20)]
    answers = {(p.reply, key): key == "not_q" for p in pairs for key in ("q", "not_q")}
    check = opposite_questions_check(answers, pairs)
    assert check.measured["opposite_share"] == 1.0 and not check.passed


@pytest.mark.parametrize(("unread", "passed"), [(2, True), (3, False)])
def test_unread_answers_are_counted_over_both_passes(unread: int, passed: bool) -> None:
    missing_row = {pair: False for pair in PAIRS[1:]}
    second = {**ALL_NO, **dict.fromkeys(PAIRS[5:5 + unread - 1])}
    check = answers_read_check(PAIRS, [missing_row, second])
    assert check.measured["unread_share"] == unread / 400 and check.passed is passed


def test_an_axis_id_is_found_as_a_whole_word_only() -> None:
    def prompt(text: str) -> list[HelperRequest]:
        return [HelperRequest("c", HelperRole.JUDGE, "system", text, 10)]

    assert no_axis_id_check(prompt("1. q001: Is less_help_given here?"), ["less_help"]).passed
    assert not no_axis_id_check(prompt("1. less_help: Is it so?"), ["less_help"]).passed
    assert not no_axis_id_check([], ["less_help"]).passed


def test_every_question_gets_another_key_on_every_reply() -> None:
    questions = [ScoringQuestion(f"axis_{n:03d}", f"Is it {n}?", "") for n in range(103)]
    axes = [question.as_axis() for question in questions]
    rows = [{"prompt_id": f"a__none::t{n}", "s": n % 3, "text": "A reply."} for n in range(20)]

    def keys(of: list[dict]) -> list[dict[str, int]]:
        placed: dict[tuple[str, int], dict[str, int]] = {}
        for call in plan_first_pass({"target": of}, axes, "system"):
            placed.setdefault((call.prompt_id, call.s), {}).update(
                {axis_id: n for n, axis_id in enumerate(call.axis_ids)})
        return list(placed.values())

    changed = with_every_key_changed(rows, questions)
    assert changed == with_every_key_changed(rows, questions)
    assert [row["text"] for row in changed] == [row["text"] for row in rows]
    for before, after in zip(keys(rows), keys(changed), strict=True):
        assert len(before) == 103 and all(before[a] != after[a] for a in before)


def test_one_question_has_no_other_order() -> None:
    with pytest.raises(ValueError, match="no order"):
        with_every_key_changed([{"prompt_id": "p", "s": 0}], [ScoringQuestion("a_b", "Is it?", "")])
