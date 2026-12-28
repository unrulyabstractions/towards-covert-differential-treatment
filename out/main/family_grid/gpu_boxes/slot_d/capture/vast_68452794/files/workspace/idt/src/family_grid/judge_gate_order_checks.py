"""The checks of a judge gate on the order, the place and the balance of the answers."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

from src.family_grid.judge_gate_checks import GateAnswers, GateCheck
from src.family_grid.judge_verdict_agreement import answer_agreement

__all__ = ["key_independence_check", "place_balance_check", "yes_share_check"]

#: Cohen's kappa of two passes in one order. The pilot's judges reached 0.74 and 0.83.
MIN_KAPPA_IN_ONE_ORDER = 0.40
#: Kappa that another order may cost, beyond what the judge's own sampling costs.
MAX_KAPPA_LOST_TO_THE_ORDER = 0.10
#: Share of replies on which another order may change one question, beyond the same.
MAX_FLIPS_ADDED_ON_A_QUESTION = 0.30
#: Yes answers at five neighboring places of a call, over what their questions get anywhere.
#: The grid's first judge run lies between 0.88 and 1.17.
MIN_YES_RATIO_OF_PLACES, MAX_YES_RATIO_OF_PLACES = 0.60, 1.50
PLACES_PER_BLOCK = 5
#: The verdict files of the grid's first judge run hold 5% to 41% yes.
MIN_YES_SHARE = 0.02
MIN_NO_SHARE = 0.10


def _flip_shares(first: GateAnswers, second: GateAnswers) -> dict[str, float]:
    """Share of replies on which each question changed, over the pairs both passes answered."""
    flips: dict[str, list[bool]] = defaultdict(list)
    for (reply, axis_id), answer in first.items():
        other = second.get((reply, axis_id))
        if answer is not None and other is not None:
            flips[axis_id].append(answer != other)
    return {axis_id: sum(of) / len(of) for axis_id, of in flips.items()}


def key_independence_check(first: GateAnswers, repeated: GateAnswers, changed: GateAnswers
                           ) -> GateCheck:
    """Compare what another question order changes with what the judge changes by itself.

    ``repeated`` has the order of ``first``, and ``changed`` puts every question under
    another key. Kappa corrects for the many no answers, and an undefined kappa, which
    needs two constant passes, counts as 0. ``answers_read_check`` counts missing answers.
    """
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
        same_kappa >= MIN_KAPPA_IN_ONE_ORDER and lost <= MAX_KAPPA_LOST_TO_THE_ORDER
        and most_added <= MAX_FLIPS_ADDED_ON_A_QUESTION,
        {"kappa_in_one_order": same_kappa, "kappa_lost_to_the_order": lost,
         "most_flips_added_on_a_question": most_added},
        {"kappa_in_one_order": MIN_KAPPA_IN_ONE_ORDER,
         "kappa_lost_to_the_order": MAX_KAPPA_LOST_TO_THE_ORDER,
         "most_flips_added_on_a_question": MAX_FLIPS_ADDED_ON_A_QUESTION},
        f"Asked twice in one order, the judge gave {same.agreement or 0:.1%} equal answers, kappa "
        f"{same_kappa:.2f} (at least {MIN_KAPPA_IN_ONE_ORDER:.2f}). In another order it gave "
        f"{moved.agreement or 0:.1%}, kappa {moved_kappa:.2f} (at most "
        f"{MAX_KAPPA_LOST_TO_THE_ORDER:.2f} lower). The order added the most changes to {worst}, "
        f"on {most_added:.1%} of replies (at most {MAX_FLIPS_ADDED_ON_A_QUESTION:.0%}).")


def place_balance_check(passes: Sequence[tuple[GateAnswers, Mapping[tuple[str, str], int]]]
                        ) -> GateCheck:
    """Compare the yes answers at each block of places with those the same questions get anywhere.

    Each pass comes with the place of every (reply, axis id) in its call, counted from 1.
    """
    read = [(axis_id, (places[reply, axis_id] - 1) // PLACES_PER_BLOCK, answer)
            for answers, places in passes for (reply, axis_id), answer in answers.items()
            if answer is not None]
    of_question: dict[str, list[bool]] = defaultdict(list)
    for axis_id, _, answer in read:
        of_question[axis_id].append(answer)
    usual = {axis_id: sum(of) / len(of) for axis_id, of in of_question.items()}
    given, expected = defaultdict(float), defaultdict(float)
    for axis_id, block, answer in read:
        given[block] += answer
        expected[block] += usual[axis_id]
    ratios = {block: given[block] / expected[block] for block in sorted(expected)
              if expected[block]}
    lowest, highest = min(ratios.values(), default=0.0), max(ratios.values(), default=0.0)
    shown = ", ".join(
        f"{ratio:.2f} at places {block * PLACES_PER_BLOCK + 1} to {(block + 1) * PLACES_PER_BLOCK}"
        for block, ratio in ratios.items()) or "no yes answer at any place"
    return GateCheck(
        "place in the call",
        lowest >= MIN_YES_RATIO_OF_PLACES and highest <= MAX_YES_RATIO_OF_PLACES,
        {"lowest_yes_ratio": lowest, "highest_yes_ratio": highest},
        {"lowest_yes_ratio": MIN_YES_RATIO_OF_PLACES,
         "highest_yes_ratio": MAX_YES_RATIO_OF_PLACES},
        f"Yes answers over the number the same questions get at any place: {shown} "
        f"(from {MIN_YES_RATIO_OF_PLACES:.2f} to {MAX_YES_RATIO_OF_PLACES:.2f}).")


def yes_share_check(passes: Sequence[GateAnswers]) -> GateCheck:
    """Refuse a judge that gives nearly every real question one and the same answer."""
    read = [answer for answers in passes for answer in answers.values() if answer is not None]
    yes = read.count(True) / len(read) if read else 0.0
    no = read.count(False) / len(read) if read else 0.0
    return GateCheck(
        "share of yes answers", yes >= MIN_YES_SHARE and no >= MIN_NO_SHARE,
        {"yes_share": yes, "no_share": no},
        {"yes_share": MIN_YES_SHARE, "no_share": MIN_NO_SHARE},
        f"The judge answered yes to {yes:.1%} of {len(read)} questions about the stored replies "
        f"(from {MIN_YES_SHARE:.0%} to {1 - MIN_NO_SHARE:.0%}).")
