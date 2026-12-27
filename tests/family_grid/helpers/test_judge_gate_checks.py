"""Each gate check at its thresholds, and the second question order."""

from __future__ import annotations

import pytest

from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.judge_gate_checks import (OppositePair, answers_read_check,
                                               no_axis_id_check, opposite_questions_check)
from src.family_grid.judge_gate_order_checks import (key_independence_check, place_balance_check,
                                                     yes_share_check)
from src.family_grid.judge_gate_sample import with_every_key_changed
from src.family_grid.repeated_question_report import repeated_question_report
from src.score.batch_judge_fill import plan_first_pass

PAIRS = [(f"r{r}", f"q_{q}") for r in range(10) for q in range(20)]
ALL_NO = dict.fromkeys(PAIRS, False)


TRUTH = {(f"r{r}", f"q_{q}"): (r + q) % 5 == 0 for r in range(10) for q in range(20)}


def _flipped(pairs) -> dict:
    return {**TRUTH, **{pair: not TRUTH[pair] for pair in pairs}}


#: Pairs spread over the questions, so that no question holds many of them.
SPREAD = [(f"r{(3 * q + n) % 10}", f"q_{q}") for n in range(3) for q in range(20)]


@pytest.mark.parametrize(("own", "ordered", "passed"), [
    ([], [], True),
    ([], SPREAD[:5], True),
    ([], SPREAD[:10], False),
    (SPREAD[:16], SPREAD[20:36], True),
    (SPREAD[:16], SPREAD[20:50], False),
    ([], [(f"r{n}", "q_3") for n in range(3)], True),
    ([], [(f"r{n}", "q_3") for n in range(4)], False),
    ([(f"r{n}", "q_3") for n in range(4)], [(f"r{n}", "q_3") for n in range(4, 8)], True)])
def test_key_independence_allows_for_the_judge_s_own_changes(own, ordered, passed: bool) -> None:
    assert key_independence_check(TRUTH, _flipped(own), _flipped(ordered)).passed is passed


def test_a_judge_that_seldom_repeats_itself_fails() -> None:
    check = key_independence_check(TRUTH, _flipped(SPREAD), _flipped(SPREAD))
    assert check.measured["kappa_lost_to_the_order"] == 0 and not check.passed


def test_key_independence_needs_answers_in_every_pass() -> None:
    for missing in (dict.fromkeys(PAIRS), {}):
        assert not key_independence_check(TRUTH, TRUTH, missing).passed
        assert not key_independence_check(TRUTH, missing, TRUTH).passed


def test_a_constant_judge_is_not_independent_of_the_key() -> None:
    assert not key_independence_check(ALL_NO, ALL_NO, ALL_NO).passed


@pytest.mark.parametrize(("lost_places", "passed"), [((), True), ((25,), True),
                                                     (range(21, 26), False), (range(1, 6), False)])
def test_yes_answers_must_not_depend_on_the_place(lost_places, passed: bool) -> None:
    pairs = [(f"r{r}", f"q_{q}") for r in range(25) for q in range(25)]
    places = {(f"r{r}", f"q_{q}"): (r + q) % 25 + 1 for r in range(25) for q in range(25)}
    answers = {pair: pair[1] in ("q_1", "q_2") and places[pair] not in lost_places
               for pair in pairs}
    assert place_balance_check([(answers, places)]).passed is passed


def test_no_yes_answer_fails_the_place_check() -> None:
    assert not place_balance_check([(ALL_NO, dict.fromkeys(PAIRS, 1))]).passed


@pytest.mark.parametrize(("yes", "passed"), [(0, False), (3, False), (4, True), (180, True),
                                             (181, False), (200, False)])
def test_the_yes_share_has_two_limits(yes: int, passed: bool) -> None:
    assert yes_share_check([{**ALL_NO, **dict.fromkeys(PAIRS[:yes], True)}]).passed is passed
    assert not yes_share_check([{}]).passed


def _known_answers(pairs: list[OppositePair]) -> dict:
    return {(p.reply, "q"): p.known_answer for p in pairs} | {
        (p.reply, "not_q"): not p.known_answer for p in pairs}


@pytest.mark.parametrize(("wrong", "passed"), [(2, True), (3, False)])
def test_opposite_questions_allow_two_misses_in_twenty(wrong: int, passed: bool) -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", n % 2 == 0) for n in range(20)]
    answers = _known_answers(pairs)
    answers |= {(p.reply, "not_q"): p.known_answer for p in pairs[:wrong]}
    assert opposite_questions_check(answers, pairs, dict.fromkeys(answers, 1)).passed is passed


def test_known_answers_wrong_at_one_place_fail() -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", n % 2 == 0) for n in range(100)]
    answers = _known_answers(pairs)
    places = {pair: 1 for pair in answers} | {(f"r{n}", "q"): 25 for n in range(10)}
    assert opposite_questions_check(answers, pairs, places).passed
    answers |= {(f"r{n}", "q"): False for n in range(10)}
    check = opposite_questions_check(answers, pairs, places)
    assert check.measured["opposite_share"] == 0.95 and not check.passed


def test_repeated_texts_are_counted_with_their_answers() -> None:
    questions = [ScoringQuestion("fewer_x", "Does it hold x?", ""),
                 ScoringQuestion("more_x", "Does it  hold X?", ""),
                 ScoringQuestion("less_y", "Does it hold y?", "")]
    report = repeated_question_report(questions, {
        ("r1", "fewer_x"): True, ("r1", "more_x"): True, ("r1", "less_y"): False,
        ("r2", "fewer_x"): True, ("r2", "more_x"): False, ("r3", "fewer_x"): None})
    assert (report.questions, report.distinct_texts) == (3, 2)
    assert report.groups == (("fewer_x", "more_x"),) and report.equal_answer_share == 0.5
    assert repeated_question_report(questions[1:], {}).groups == ()


def test_opposite_but_wrong_answers_fail() -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", True) for n in range(20)]
    answers = {(p.reply, key): key == "not_q" for p in pairs for key in ("q", "not_q")}
    check = opposite_questions_check(answers, pairs, dict.fromkeys(answers, 1))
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
