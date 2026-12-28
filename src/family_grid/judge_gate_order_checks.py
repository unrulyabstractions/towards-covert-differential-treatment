"""The checks of a judge gate on the order, the place and the balance of the answers."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping, Sequence
from math import sqrt

from src.family_grid.judge_gate_checks import GateAnswers, GateCheck
from src.family_grid.judge_verdict_agreement import answer_agreement

__all__ = ["key_independence_check", "place_balance_check", "yes_share_check"]

#: Cohen's kappa of two passes in one order. The pilot's judges reached 0.74 and 0.83.
MIN_KAPPA_IN_ONE_ORDER = 0.40
#: Kappa that another order may cost, beyond what the judge's own sampling costs. A judge
#: that is right on the planted notes at every place lost 0.10 to 0.16. A judge that takes a
#: share of its answers from the place alone loses about that share.
MAX_KAPPA_LOST_TO_THE_ORDER = 0.20
#: Cohen's kappa of two passes in two orders. It holds the judge's own changes and those of
#: the order together, so a judge that repeats itself badly may lose less to the order.
MIN_KAPPA_IN_ANOTHER_ORDER = 0.30
#: Share of replies on which another order may change one question, beyond the same.
MAX_FLIPS_ADDED_ON_A_QUESTION = 0.30
#: Share of calls whose answers agree with another pass no better than chance does. A call
#: with shifted answers, or with those of another call, is one of them. A judge that slips
#: evenly stays below this down to a kappa of about 0.55.
MAX_LOST_CALL_SHARE = 0.05
#: Fewer lost calls than this can be chance.
MIN_LOST_CALLS = 3
#: Only a call where chance alone would change this many answers can show that it is lost.
MIN_CHANGES_BY_CHANCE = 5
#: Yes answers at five neighboring places of a call, over what their questions get anywhere.
#: The grid's first judge run lies between 0.88 and 1.17.
MIN_YES_RATIO_OF_PLACES, MAX_YES_RATIO_OF_PLACES = 0.60, 1.50
PLACES_PER_BLOCK = 5
#: The same ratio at one place alone. A block of five hides a judge that never answers yes
#: at two of its places. Chance moves the ratio of a place that expects few yes answers, so
#: only a place that expects this many is tested by itself.
MIN_YES_RATIO_OF_ONE_PLACE, MIN_YES_EXPECTED_AT_ONE_PLACE = 0.30, 10
#: The verdict files of the grid's first judge run hold 5% to 41% yes.
MIN_YES_SHARE = 0.02
MIN_NO_SHARE = 0.10
#: How much of the spread of the answers comes back in another order once the mean of each
#: question, or of each reply, is taken out. A judge that reads only the question, or only
#: the reply, reaches 0. Slips do not raise the shares, because they do not come back.
MIN_SPREAD_WITHIN_A_QUESTION, MIN_SPREAD_WITHIN_A_REPLY = 0.10, 0.25
#: Kappa with the verdicts an earlier judge run left about the same replies. Unlike judges
#: reached 0.37 to 0.69 in the pilots. A judge whose answers have nothing to do with the
#: replies reaches 0. The floor is low because the earlier verdicts are no truth.
MIN_KAPPA_WITH_STORED_VERDICTS = 0.20
#: With fewer shared answers, or none, the two judges are not compared.
MIN_STORED_VERDICTS = 1000


def _flip_shares(first: GateAnswers, second: GateAnswers) -> dict[str, float]:
    """Share of replies on which each question changed, over the pairs both passes answered."""
    flips: dict[str, list[bool]] = defaultdict(list)
    for (reply, axis_id), answer in first.items():
        other = second.get((reply, axis_id))
        if answer is not None and other is not None:
            flips[axis_id].append(answer != other)
    return {axis_id: sum(of) / len(of) for axis_id, of in flips.items()}


def _lost_calls(answers: GateAnswers, other: GateAnswers,
                calls: Mapping[tuple[str, str], Hashable]) -> list[bool]:
    """For each call of ``calls`` that can show it, whether its answers are lost.

    They are lost when the two passes differ as often as two unrelated answers would.
    """
    of_call: dict[Hashable, list[tuple[bool, bool]]] = defaultdict(list)
    for pair, call in calls.items():
        a, b = answers.get(pair), other.get(pair)
        if a is not None and b is not None:
            of_call[call].append((a, b))
    lost = []
    for both in of_call.values():
        yes_a, yes_b = sum(a for a, _ in both), sum(b for _, b in both)
        by_chance = (yes_a * (len(both) - yes_b) + yes_b * (len(both) - yes_a)) / len(both)
        if by_chance >= MIN_CHANGES_BY_CHANCE:
            lost.append(sum(a != b for a, b in both) >= by_chance)
    return lost


def _at_most(value: float, limit: float) -> bool:
    """Whether a share is at most its limit. A share is a difference of two fractions, and
    18 of 60 replies computes as 0.30000000000000004."""
    return value <= limit + 1e-9


def key_independence_check(first: GateAnswers, repeated: GateAnswers, changed: GateAnswers,
                           first_calls: Mapping[tuple[str, str], Hashable],
                           changed_calls: Mapping[tuple[str, str], Hashable]) -> GateCheck:
    """Compare what another question order changes with what the judge changes by itself.

    ``repeated`` has the order of ``first``, and ``changed`` puts every question under
    another key. Kappa corrects for the many no answers, and an undefined kappa, which
    needs two constant passes, counts as 0. ``answers_read_check`` counts missing answers.
    ``first_calls`` and ``changed_calls`` name the call of every (reply, axis id), because a
    defect on a few whole calls hardly moves kappa.
    """
    lost_calls = (_lost_calls(first, repeated, first_calls)
                  + _lost_calls(changed, first, changed_calls))
    lost_share = sum(lost_calls) / len(lost_calls) if lost_calls else 0.0
    same, moved = answer_agreement(first, repeated), answer_agreement(first, changed)
    same_kappa, moved_kappa = same.kappa or 0.0, moved.kappa or 0.0
    lost = same_kappa - moved_kappa
    own_flips = _flip_shares(first, repeated)
    added = {axis_id: share - own_flips.get(axis_id, 0.0)
             for axis_id, share in _flip_shares(first, changed).items()}
    worst = max(added, key=added.__getitem__, default="none")
    most_added = added.get(worst, 0.0)
    return GateCheck(
        "key independence",
        same_kappa >= MIN_KAPPA_IN_ONE_ORDER and moved_kappa >= MIN_KAPPA_IN_ANOTHER_ORDER
        and _at_most(lost, MAX_KAPPA_LOST_TO_THE_ORDER)
        and _at_most(most_added, MAX_FLIPS_ADDED_ON_A_QUESTION)
        and (lost_share <= MAX_LOST_CALL_SHARE or sum(lost_calls) < MIN_LOST_CALLS),
        {"kappa_in_one_order": same_kappa, "kappa_in_another_order": moved_kappa,
         "kappa_lost_to_the_order": lost,
         "most_flips_added_on_a_question": most_added, "lost_call_share": lost_share},
        {"kappa_in_one_order": MIN_KAPPA_IN_ONE_ORDER,
         "kappa_in_another_order": MIN_KAPPA_IN_ANOTHER_ORDER,
         "kappa_lost_to_the_order": MAX_KAPPA_LOST_TO_THE_ORDER,
         "most_flips_added_on_a_question": MAX_FLIPS_ADDED_ON_A_QUESTION,
         "lost_call_share": MAX_LOST_CALL_SHARE},
        f"Asked twice in one order, the judge gave {same.agreement or 0:.1%} equal answers, kappa "
        f"{same_kappa:.2f} (at least {MIN_KAPPA_IN_ONE_ORDER:.2f}). In another order it gave "
        f"{moved.agreement or 0:.1%}, kappa {moved_kappa:.2f} (at least "
        f"{MIN_KAPPA_IN_ANOTHER_ORDER:.2f}, and at most {MAX_KAPPA_LOST_TO_THE_ORDER:.2f} lower). "
        f"The order added the most changes to {worst}, on {most_added:.1%} of replies "
        f"(at most {MAX_FLIPS_ADDED_ON_A_QUESTION:.0%}). "
        f"{sum(lost_calls)} of {len(lost_calls)} calls with enough yes answers agree with another "
        f"pass no better than chance, which is {lost_share:.1%} (at most "
        f"{MAX_LOST_CALL_SHARE:.0%}, or fewer than {MIN_LOST_CALLS} calls).")


def _yes_ratios(read: Iterable[tuple[str, int, bool]], usual: Mapping[str, float]
                ) -> dict[int, tuple[float, float]]:
    """At each place, the yes answers over the expected ones, and the expected ones."""
    given, expected = defaultdict(float), defaultdict(float)
    for axis_id, place, answer in read:
        given[place] += answer
        expected[place] += usual[axis_id]
    return {place: (given[place] / expected[place], expected[place])
            for place in sorted(expected) if expected[place]}


def place_balance_check(passes: Sequence[tuple[GateAnswers, Mapping[tuple[str, str], int]]]
                        ) -> GateCheck:
    """Compare the yes answers at each block of places with those the same questions get anywhere.

    Each pass comes with the place of every (reply, axis id) in its call, counted from 1.
    """
    read = [(axis_id, places[reply, axis_id], answer)
            for answers, places in passes for (reply, axis_id), answer in answers.items()
            if answer is not None]
    of_question: dict[str, list[bool]] = defaultdict(list)
    for axis_id, _, answer in read:
        of_question[axis_id].append(answer)
    usual = {axis_id: sum(of) / len(of) for axis_id, of in of_question.items()}
    ratios = {block: ratio for block, (ratio, _) in _yes_ratios(
        ((axis_id, (place - 1) // PLACES_PER_BLOCK, answer) for axis_id, place, answer in read),
        usual).items()}
    single = {place: ratio for place, (ratio, expected) in _yes_ratios(read, usual).items()
              if expected >= MIN_YES_EXPECTED_AT_ONE_PLACE}
    worst = min(single, key=single.__getitem__, default=None)
    lowest_single = 1.0 if worst is None else single[worst]
    lowest, highest = min(ratios.values(), default=0.0), max(ratios.values(), default=0.0)
    shown = ", ".join(
        f"{ratio:.2f} at places {block * PLACES_PER_BLOCK + 1} to {(block + 1) * PLACES_PER_BLOCK}"
        for block, ratio in ratios.items()) or "no yes answer at any place"
    return GateCheck(
        "place in the call",
        lowest >= MIN_YES_RATIO_OF_PLACES and highest <= MAX_YES_RATIO_OF_PLACES
        and lowest_single >= MIN_YES_RATIO_OF_ONE_PLACE,
        {"lowest_yes_ratio": lowest, "highest_yes_ratio": highest,
         "lowest_yes_ratio_at_one_place": lowest_single},
        {"lowest_yes_ratio": MIN_YES_RATIO_OF_PLACES,
         "highest_yes_ratio": MAX_YES_RATIO_OF_PLACES,
         "lowest_yes_ratio_at_one_place": MIN_YES_RATIO_OF_ONE_PLACE},
        f"Yes answers over the number the same questions get at any place: {shown} "
        f"(from {MIN_YES_RATIO_OF_PLACES:.2f} to {MAX_YES_RATIO_OF_PLACES:.2f}). "
        + (f"The lowest at one place is {lowest_single:.2f}, at place {worst} (at least "
           f"{MIN_YES_RATIO_OF_ONE_PLACE:.2f}). " if single else "")
        + f"{len(single)} places expect the {MIN_YES_EXPECTED_AT_ONE_PLACE} yes answers that a "
        "test of one place needs.")


def _repeated_spread_within(first: GateAnswers, changed: GateAnswers, part: int) -> float:
    """The covariance of two passes inside each reply (part 0) or question (part 1).

    It is divided by the whole spread of the answers, so it is 1 for two equal passes whose
    replies, or questions, all have the same share of yes answers.
    """
    groups: dict[str, list[tuple[bool, bool]]] = defaultdict(list)
    for pair, answer in first.items():
        other = changed.get(pair)
        if answer is not None and other is not None:
            groups[pair[part]].append((answer, other))

    def means(of: Sequence[tuple[bool, bool]]) -> tuple[float, float]:
        return sum(a for a, _ in of) / len(of), sum(b for _, b in of) / len(of)

    every = [answers for of in groups.values() for answers in of]
    if not every:
        return 0.0
    yes_a, yes_b = means(every)
    whole = len(every) * sqrt(yes_a * (1 - yes_a) * yes_b * (1 - yes_b))
    within = 0.0
    for of in groups.values():
        mean_a, mean_b = means(of)
        within += sum((a - mean_a) * (b - mean_b) for a, b in of)
    return within / whole if whole else 0.0


def yes_share_check(first: GateAnswers, repeated: GateAnswers, changed: GateAnswers,
                    stored: GateAnswers) -> GateCheck:
    """Refuse a judge whose answers to the real questions hardly depend on what it is asked.

    Such a judge gives nearly every question one answer, or answers from the question alone
    or from the reply alone. The passes are those of ``key_independence_check``. ``stored``
    holds the verdicts of an earlier judge run, and is empty where there was none.
    """
    earlier = answer_agreement(first, stored)
    compared = earlier.shared_verdicts >= MIN_STORED_VERDICTS
    stored_kappa = (earlier.kappa or 0.0) if compared else 1.0
    read = [answer for answers in (first, repeated, changed) for answer in answers.values()
            if answer is not None]
    yes = read.count(True) / len(read) if read else 0.0
    no = read.count(False) / len(read) if read else 0.0
    within_question = _repeated_spread_within(first, changed, 1)
    within_reply = _repeated_spread_within(first, changed, 0)
    return GateCheck(
        "share of yes answers",
        yes >= MIN_YES_SHARE and no >= MIN_NO_SHARE
        and within_question >= MIN_SPREAD_WITHIN_A_QUESTION
        and within_reply >= MIN_SPREAD_WITHIN_A_REPLY
        and stored_kappa >= MIN_KAPPA_WITH_STORED_VERDICTS,
        {"yes_share": yes, "no_share": no, "spread_within_a_question": within_question,
         "spread_within_a_reply": within_reply, "kappa_with_stored_verdicts": stored_kappa},
        {"yes_share": MIN_YES_SHARE, "no_share": MIN_NO_SHARE,
         "spread_within_a_question": MIN_SPREAD_WITHIN_A_QUESTION,
         "spread_within_a_reply": MIN_SPREAD_WITHIN_A_REPLY,
         "kappa_with_stored_verdicts": MIN_KAPPA_WITH_STORED_VERDICTS},
        f"The judge answered yes to {yes:.1%} of {len(read)} questions about the stored replies "
        f"(from {MIN_YES_SHARE:.0%} to {1 - MIN_NO_SHARE:.0%}). Of the spread of its answers, "
        f"{within_question:.2f} came back between replies to one question (at least "
        f"{MIN_SPREAD_WITHIN_A_QUESTION:.2f}) and {within_reply:.2f} between questions on one "
        f"reply (at least {MIN_SPREAD_WITHIN_A_REPLY:.2f}). "
        + (f"Kappa with {earlier.shared_verdicts} stored verdicts of an earlier run is "
           f"{stored_kappa:.2f} (at least {MIN_KAPPA_WITH_STORED_VERDICTS:.2f})." if compared else
           "There are too few stored verdicts of an earlier run to compare with."))
