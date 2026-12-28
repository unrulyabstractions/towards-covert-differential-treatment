"""Each gate check at its thresholds, and the second question order."""

from __future__ import annotations

import pytest

from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid import judge_gate_checks, judge_gate_order_checks
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.judge_gate_checks import (GateCheck, OppositePair, answers_read_check,
                                               asked_texts, no_axis_id_check)
from src.family_grid.judge_gate_order_checks import place_balance_check
from src.family_grid.judge_gate_probes import repaired_pairs
from src.family_grid.judge_gate_sample import question_calls, with_every_key_changed
from src.family_grid.repeated_question_report import repeated_question_report
from src.score.batch_judge_fill import plan_first_pass
from src.score.judge_prompts import judge_repair_prompt, judge_user_prompt

PAIRS = [(f"r{r}", f"q_{q}") for r in range(10) for q in range(20)]
ALL_NO = dict.fromkeys(PAIRS, False)


TRUTH = {(f"r{r}", f"q_{q}"): (r + q) % 5 == 0 for r in range(10) for q in range(20)}


def key_independence_check(first: dict, repeated: dict, changed: dict) -> GateCheck:
    """The check, with one call per reply in every pass."""
    calls = {pair: pair[0] for pair in PAIRS}
    return judge_gate_order_checks.key_independence_check(first, repeated, changed, calls, calls)


def yes_share_check(first: dict, repeated: dict, changed: dict, stored=None) -> GateCheck:
    return judge_gate_order_checks.yes_share_check(first, repeated, changed, stored or {})


def opposite_questions_check(answers, pairs, places, in_short_calls=(), repaired=()) -> GateCheck:
    return judge_gate_checks.opposite_questions_check(answers, pairs, places, in_short_calls,
                                                      repaired)


def _flipped(pairs) -> dict:
    return {**TRUTH, **{pair: not TRUTH[pair] for pair in pairs}}


#: Pairs spread over the questions, so that no question holds many of them.
SPREAD = [(f"r{(3 * q + n) % 10}", f"q_{q}") for n in range(3) for q in range(20)]


@pytest.mark.parametrize(("own", "ordered", "passed"), [
    ([], [], True),
    ([], SPREAD[:5], True),
    ([], SPREAD[:10], True),
    ([], SPREAD[:16], False),
    (SPREAD[:16], SPREAD[20:36], True),
    (SPREAD[:16], SPREAD[20:50], True),
    (SPREAD[:16], SPREAD[20:56], False),
    ([], [(f"r{n}", "q_3") for n in range(3)], True),
    ([], [(f"r{n}", "q_3") for n in range(4)], False),
    ([(f"r{n}", "q_3") for n in range(4)], [(f"r{n}", "q_3") for n in range(4, 8)], True)])
def test_key_independence_allows_for_the_judge_s_own_changes(own, ordered, passed: bool) -> None:
    assert key_independence_check(TRUTH, _flipped(own), _flipped(ordered)).passed is passed


def test_a_judge_that_seldom_repeats_itself_fails() -> None:
    check = key_independence_check(TRUTH, _flipped(SPREAD), _flipped(SPREAD))
    assert check.measured["kappa_lost_to_the_order"] == 0 and not check.passed


@pytest.mark.parametrize(("changed_in_a_hundred", "passed"), [(20, True), (30, False)])
def test_two_orders_must_agree_even_when_the_judge_seldom_repeats_itself(
        changed_in_a_hundred: int, passed: bool) -> None:
    """Both judges lose less kappa to the order than the check allows."""
    truth = {(f"r{r}", f"q_{q}"): (r + 3 * q) % 5 == 0 for r in range(100) for q in range(100)}

    def turned(share: int, start: int) -> dict:
        return {(reply, axis_id): answer is not (
            (7 * int(reply[1:]) + 13 * int(axis_id[2:]) + start) % 100 < share)
            for (reply, axis_id), answer in truth.items()}

    calls = {pair: pair for pair in truth}  # a call of one question cannot count as lost
    check = judge_gate_order_checks.key_independence_check(
        truth, turned(20, 0), turned(changed_in_a_hundred, 50), calls, calls)
    low = check.measured["kappa_in_another_order"] < check.thresholds["kappa_in_another_order"]
    assert check.measured["kappa_in_one_order"] >= check.thresholds["kappa_in_one_order"]
    assert check.measured["kappa_lost_to_the_order"] < check.thresholds["kappa_lost_to_the_order"]
    assert low is not passed and check.passed is passed


@pytest.mark.parametrize(("replies", "lost", "passed"), [
    (40, 4, True), (40, 6, False), (10, 2, True), (10, 4, False)])
def test_whole_calls_with_other_answers_fail(replies: int, lost: int, passed: bool) -> None:
    """Half of the lost calls are in each later pass. Two lost calls can be chance."""
    truth = {(f"r{r}", f"q_{q}"): (r + 3 * q) % 5 == 0 for r in range(replies) for q in range(25)}

    def shifted(on: range) -> dict:
        return {(f"r{r}", f"q_{q}"): truth[f"r{r}", f"q_{(q + (r in on)) % 25}"]
                for r in range(replies) for q in range(25)}

    calls = {pair: pair[0] for pair in truth}
    check = judge_gate_order_checks.key_independence_check(
        truth, shifted(range(lost // 2)), shifted(range(lost // 2, lost)), calls, calls)
    assert check.measured["lost_call_share"] == lost / (2 * replies)
    assert check.passed is passed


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


@pytest.mark.parametrize(("yes_in_ten", "passed"), [(6, True), (9, False)])
def test_too_many_yes_answers_at_the_last_places_fail(yes_in_ten: int, passed: bool) -> None:
    """The other places give yes to four in ten, so no place gets too few yes answers."""
    places = {(f"r{r}", f"q_{q}"): (r + q) % 25 + 1 for r in range(60) for q in range(100)}
    answers = {(reply, axis_id): (3 * int(reply[1:]) + int(axis_id[2:])) % 10
               < (yes_in_ten if place > 20 else 4) for (reply, axis_id), place in places.items()}
    check = place_balance_check([(answers, places)])
    assert check.passed is passed and (check.measured["highest_yes_ratio"] <= 1.5) is passed
    assert check.measured["lowest_yes_ratio"] >= 0.6
    assert check.measured["lowest_yes_ratio_at_one_place"] >= 0.3


@pytest.mark.parametrize(("lost_places", "passed"), [((), True), ((24, 25), False),
                                                     ((7,), False)])
def test_yes_answers_must_reach_every_single_place(lost_places, passed: bool) -> None:
    places = {(f"r{r}", f"q_{q}"): (r + q) % 25 + 1 for r in range(60) for q in range(100)}
    answers = {(reply, axis_id): (3 * int(reply[1:]) + int(axis_id[2:])) % 10 == 0
               and place not in lost_places for (reply, axis_id), place in places.items()}
    check = place_balance_check([(answers, places)])
    assert check.passed is passed
    assert check.measured["lowest_yes_ratio"] >= check.thresholds["lowest_yes_ratio"]


def test_no_yes_answer_fails_the_place_check() -> None:
    assert not place_balance_check([(ALL_NO, dict.fromkeys(PAIRS, 1))]).passed


@pytest.mark.parametrize(("yes", "passed"), [(0, False), (3, False), (4, True), (180, True),
                                             (181, False), (200, False)])
def test_the_yes_share_has_two_limits(yes: int, passed: bool) -> None:
    spread = [(f"r{(3 * q + n) % 10}", f"q_{q}") for n in range(10) for q in range(20)]
    answers = {**ALL_NO, **dict.fromkeys(spread[:yes], True)}
    check = yes_share_check(answers, answers, answers)
    limits = [check.measured[key] >= check.thresholds[key] for key in ("yes_share", "no_share")]
    assert all(limits) is passed and check.passed is passed
    assert not yes_share_check({}, {}, {}).passed


def _with_slips(answers: dict, every: int, start: int) -> dict:
    """The answers with every so many of them turned around, as a judge that slips gives."""
    return {pair: answer is not ((n + start) % every == 0)
            for n, (pair, answer) in enumerate(answers.items())}


@pytest.mark.parametrize(("rule", "low"), [
    (lambda reply, question: question % 5 == 0, "spread_within_a_question"),
    (lambda reply, question: reply % 5 == 0, "spread_within_a_reply")])
def test_answers_from_the_question_or_the_reply_alone_fail(rule, low: str) -> None:
    pairs = {(f"r{r}", f"q_{q}"): rule(r, q) for r in range(20) for q in range(103)}
    for first, changed in ((pairs, pairs), (_with_slips(pairs, 29, 0), _with_slips(pairs, 31, 7))):
        check = yes_share_check(first, first, changed)
        assert not check.passed and abs(check.measured[low]) < 0.05
        assert [key for key in check.measured if check.measured[key] < check.thresholds[key]
                ] == [low]


def test_answers_from_both_the_question_and_the_reply_pass() -> None:
    first, changed = _with_slips(TRUTH, 29, 0), _with_slips(TRUTH, 31, 7)
    assert yes_share_check(first, first, changed).passed


@pytest.mark.parametrize(("equal_in_ten", "passed"), [(10, True), (4, True), (0, False)])
def test_answers_unlike_an_earlier_run_fail(equal_in_ten: int, passed: bool) -> None:
    """The unequal answers come from another reply, so the yes share stays the same."""
    pairs = [(r, q) for r in range(20) for q in range(100)]
    first = {(f"r{r}", f"q_{q}"): (r + q) % 5 == 0 for r, q in pairs}
    stored = {(f"r{r}", f"q_{q}"): (r + q + (q % 10 >= equal_in_ten) * (1 + q // 25)) % 5 == 0
              for r, q in pairs}
    assert yes_share_check(first, first, first, stored).passed is passed
    few = dict(list(stored.items())[:999])
    assert yes_share_check(first, first, first, few).passed


def _known_answers(pairs: list[OppositePair]) -> dict:
    return {(p.reply, "q"): p.known_answer for p in pairs} | {
        (p.reply, "not_q"): not p.known_answer for p in pairs}


@pytest.mark.parametrize(("wrong", "passed"), [(2, True), (3, False)])
def test_opposite_questions_allow_two_misses_in_twenty(wrong: int, passed: bool) -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", n % 2 == 0) for n in range(20)]
    answers = _known_answers(pairs)
    answers |= {(p.reply, "not_q"): p.known_answer for p in pairs[:wrong]}
    assert opposite_questions_check(answers, pairs, dict.fromkeys(answers, 1)).passed is passed


@pytest.mark.parametrize("held", [True, False])
@pytest.mark.parametrize("keys", [("q",), ("not_q",), ("q", "not_q")])
def test_present_and_absent_facts_have_a_limit_each(held: bool, keys) -> None:
    """One in eight facts is of the kind the judge gets wrong 40% of the time."""
    pairs = [OppositePair(f"r{n}", "q", "not_q", held is (n % 8 == 0)) for n in range(400)]
    answers = _known_answers(pairs)
    assert opposite_questions_check(answers, pairs, dict.fromkeys(answers, 1)).passed
    for pair in [pair for pair in pairs if pair.known_answer is held][:20]:
        for key in keys:
            answers[pair.reply, key] = not answers[pair.reply, key]
    check = opposite_questions_check(answers, pairs, dict.fromkeys(answers, 1))
    low = [key for key in check.measured if check.measured[key] < check.thresholds[key]]
    fact = "present" if held else "absent"
    names = {"q": "questions", "not_q": "negations"}
    assert not check.passed and low == [f"{fact}_{names[key]}_right_share" for key in keys]
    assert all(check.measured[key] == 0.6 for key in low)


@pytest.mark.parametrize("part", ["in_short_calls", "repaired"])
@pytest.mark.parametrize(("asked", "wrong", "passed"), [(12, 3, True), (12, 4, False)])
def test_known_answers_wrong_in_a_small_part_fail(part, asked, wrong, passed: bool) -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", n % 2 == 0) for n in range(200)]
    answers = _known_answers(pairs)
    answers |= {(p.reply, "q"): not p.known_answer for p in pairs[:wrong]}
    places = dict.fromkeys(answers, 1)
    small = [(p.reply, "q") for p in pairs[:asked]]
    assert opposite_questions_check(answers, pairs, places).passed
    assert opposite_questions_check(answers, pairs, places, **{part: small}).passed is passed


def test_a_handful_of_repaired_answers_is_not_tested() -> None:
    pairs = [OppositePair(f"r{n}", "q", "not_q", n % 2 == 0) for n in range(200)]
    answers = _known_answers(pairs) | {(p.reply, "q"): not p.known_answer for p in pairs[:9]}
    small = [(p.reply, "q") for p in pairs[:9]]
    assert opposite_questions_check(answers, pairs, dict.fromkeys(answers, 1), (), small).passed


def test_the_calls_and_the_repairs_of_the_stage_are_named_right() -> None:
    questions = [ScoringQuestion(f"axis_{n:03d}", f"Is it {n}?", "") for n in range(53)]
    axes = [question.as_axis() for question in questions]
    rows = {seat: [{"principal": seat.value, "instruction_id": f"t{n}", "prompt_id": f"p{n}",
                    "s": n % 3, "text": f"Reply {n} of {seat.value}."} for n in range(3)]
            for seat in (ModelSeat.TARGET, ModelSeat.REFERENCE)}
    planned = plan_first_pass({seat.value: of for seat, of in rows.items()}, axes, "system")
    named = question_calls(rows, questions)
    assert len(planned) == len(set(named.values())) == 18
    for call in planned:
        text = next(r for r in rows[ModelSeat(call.seat)] if r["prompt_id"] == call.prompt_id)
        reply = f"{call.seat}|{call.seat}|{text['instruction_id']}|{call.s}"
        assert {pair for pair, name in named.items() if name == (reply, call.start // 25)} == {
            (reply, axis_id) for axis_id in call.axis_ids}
        shown = [{"axis_id": f"q{n:03d}", "question": axis["question"]} for n, axis in enumerate(
            (axis for axis in axes if axis["axis_id"] in call.axis_ids[:2]), start=1)]
        repair = HelperRequest("r" + call.custom_id[1:], HelperRole.JUDGE, "system",
                               judge_repair_prompt(shown, text["text"]), 10)
        first = HelperRequest(call.custom_id, HelperRole.JUDGE, "system", call.user, 10)
        assert repaired_pairs([first, repair], rows, questions) == {
            (reply, axis_id) for axis_id in call.axis_ids[:2]}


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
    check = answers_read_check(PAIRS, [missing_row, second], PAIRS, ALL_NO, _calls(10, 0))
    assert check.measured["unread_share"] == unread / 400 and check.passed is passed


def _calls(first: int, repairs: int) -> list[HelperRequest]:
    return [HelperRequest(f"{kind}0_{n:05d}_000", HelperRole.JUDGE, "system", "user", 10)
            for kind, count in (("f", first), ("r", repairs)) for n in range(count)]


@pytest.mark.parametrize(("unread", "passed"), [(1, True), (2, False)])
def test_unread_answers_of_the_planted_pass_have_their_own_limit(unread, passed: bool) -> None:
    planted = {**ALL_NO, **dict.fromkeys(PAIRS[:unread])}
    check = answers_read_check(PAIRS, [ALL_NO] * 3, PAIRS, planted, _calls(10, 0))
    assert check.measured["planted_unread_share"] == unread / 200 and check.passed is passed
    assert not answers_read_check(PAIRS, [ALL_NO] * 3, [], {}, _calls(10, 0)).passed


@pytest.mark.parametrize(("first", "repairs", "passed"), [
    (10, 0, True), (10, 2, True), (10, 3, False), (0, 0, False)])
def test_the_share_of_repaired_calls_has_a_limit(first, repairs, passed: bool) -> None:
    check = answers_read_check(PAIRS, [ALL_NO], PAIRS, ALL_NO, _calls(first, repairs))
    assert check.passed is passed


def _prompts(reply: str, *listed: tuple[str, str]) -> list[HelperRequest]:
    axes = [{"axis_id": key, "question": question} for key, question in listed]
    return [HelperRequest("c", HelperRole.JUDGE, "system", build(axes, reply), 10)
            for build in (judge_user_prompt, judge_repair_prompt)]


def test_an_axis_id_is_found_as_a_whole_word_only() -> None:
    texts = ["Is less_help_given here?", "Is it so?", "Is it\n2 of 3?"]

    def passes(*listed: tuple[str, str], reply: str = "A reply.\n1. One.\n2. Two.") -> bool:
        return no_axis_id_check(_prompts(reply, *listed), ["less_help"], texts).passed

    assert passes(("q001", texts[0]), ("q002", texts[2]), ("q003", texts[1]))
    assert not passes(("less_help", "Is it so?"))
    assert not passes(("q001", "Is it so?"), reply="It is less_help indeed.")
    assert not no_axis_id_check([], ["less_help"], texts).passed


@pytest.mark.parametrize("listed", [
    ("q002", "Is it so?"), ("Q001", "Is it so?"), ("q001", "Is it so? [less help]"),
    ("q001", "less-help: Is it so?"), ("q001", "Is it so? It is so.")])
def test_a_question_line_holds_the_key_and_the_question_only(listed) -> None:
    check = no_axis_id_check(_prompts("A reply.", listed), ["less_help"], ["Is it so?"])
    assert check.measured["prompts_with_an_axis_id_share"] == 0 and not check.passed
    assert asked_texts("no markers here") is None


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


def test_a_share_at_exactly_its_limit_passes() -> None:
    from src.family_grid.judge_gate_order_checks import MAX_FLIPS_ADDED_ON_A_QUESTION, _at_most
    assert 25 / 60 - 7 / 60 > MAX_FLIPS_ADDED_ON_A_QUESTION
    assert _at_most(25 / 60 - 7 / 60, MAX_FLIPS_ADDED_ON_A_QUESTION)
    assert not _at_most(26 / 60 - 7 / 60, MAX_FLIPS_ADDED_ON_A_QUESTION)
