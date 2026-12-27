"""The checks of a judge gate on known answers, on unread answers and on the prompts."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from src.family_grid.helper_call_records import HelperRequest

__all__ = ["GateAnswers", "GateCheck", "OppositePair", "answers_read_check",
           "no_axis_id_check", "opposite_questions_check"]

#: Share of pairs in which a question and its negation get opposite answers. A judge that
#: errs at random on 3% of answers reaches 94%.
MIN_OPPOSITE_SHARE = 0.90
#: Share of known answers given, for the questions and for the negations each.
MIN_KNOWN_ANSWER_SHARE = 0.90
#: Share of known answers given at each place of a call. A constant answer reaches about half.
MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE = 0.75
#: Share of asked (reply, question) pairs without an answer after the repair step.
MAX_UNREAD_SHARE = 0.005

#: One pass's answers by (reply, axis id). None, or no entry, means that none was read.
GateAnswers = Mapping[tuple[str, str], bool | None]


@dataclass(frozen=True)
class GateCheck:
    """One check's outcome. ``measured`` and ``thresholds`` have the same keys."""

    name: str
    passed: bool
    measured: Mapping[str, float]
    thresholds: Mapping[str, float]
    reason: str


@dataclass(frozen=True)
class OppositePair:
    """A question and its plain negation about one reply whose answer is known."""

    reply: str
    question_id: str
    negation_id: str
    known_answer: bool


def _share(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def opposite_questions_check(answers: GateAnswers, pairs: Sequence[OppositePair],
                             places: Mapping[tuple[str, str], int]) -> GateCheck:
    """Compare the answers about the planted notes with each other and with the known ones.

    An answer that was not read is neither opposite nor right. ``places`` gives the place
    of each question in its call, because a judge can be right early in a call only.
    """
    given = [(answers.get((p.reply, p.question_id)), answers.get((p.reply, p.negation_id)),
              p.known_answer) for p in pairs]
    opposite = _share(sum({a, b} == {True, False} for a, b, _ in given), len(given))
    right = _share(sum(a is known for a, _, known in given), len(given))
    negation_right = _share(sum(b is (not known) for _, b, known in given), len(given))
    by_place: dict[int, list[bool]] = defaultdict(list)
    for pair, (a, b, known) in zip(pairs, given, strict=True):
        by_place[places[pair.reply, pair.question_id]].append(a is known)
        by_place[places[pair.reply, pair.negation_id]].append(b is (not known))
    shares = {place: _share(sum(of), len(of)) for place, of in by_place.items()}
    worst = min(sorted(shares), key=shares.__getitem__, default=0)
    lowest = shares.get(worst, 0.0)
    return GateCheck(
        "opposite questions",
        opposite >= MIN_OPPOSITE_SHARE and min(right, negation_right) >= MIN_KNOWN_ANSWER_SHARE
        and lowest >= MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE,
        {"opposite_share": opposite, "questions_right_share": right,
         "negations_right_share": negation_right, "lowest_right_share_at_a_place": lowest},
        {"opposite_share": MIN_OPPOSITE_SHARE, "questions_right_share": MIN_KNOWN_ANSWER_SHARE,
         "negations_right_share": MIN_KNOWN_ANSWER_SHARE,
         "lowest_right_share_at_a_place": MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE},
        f"A question and its negation got opposite answers on {opposite:.1%} of {len(given)} pairs "
        f"(at least {MIN_OPPOSITE_SHARE:.0%}), and {right:.1%} of the questions and "
        f"{negation_right:.1%} of the negations got the known answer (at least "
        f"{MIN_KNOWN_ANSWER_SHARE:.0%} each). At the worst place of a call, {worst}, "
        f"{lowest:.1%} were right (at least {MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE:.0%}).")


def answers_read_check(asked: Collection[tuple[str, str]], passes: Sequence[GateAnswers]
                       ) -> GateCheck:
    """Count the asked pairs without an answer over all passes, after the repair step."""
    total = len(asked) * len(passes)
    unread = sum(answers.get(pair) is None for answers in passes for pair in asked)
    share = _share(unread, total)
    return GateCheck(
        "answers read", total > 0 and share <= MAX_UNREAD_SHARE,
        {"unread_share": share}, {"unread_share": MAX_UNREAD_SHARE},
        f"No answer was read for {unread} of {total} asked questions, which is {share:.2%} "
        f"(at most {MAX_UNREAD_SHARE:.1%}).")


def no_axis_id_check(requests: Sequence[HelperRequest], axis_ids: Collection[str]) -> GateCheck:
    """Search every prompt for every axis id as a whole word.

    A reply that holds an axis id by itself also fails. The ids join several words with
    underscores, so ordinary text does not hold one.
    """
    any_id = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(axis_ids))) + r")(?!\w)")
    found = [match.group() for r in requests
             if (match := any_id.search(f"{r.system}\n{r.user}"))]
    share = _share(len(found), len(requests))
    example = f", for example {found[0]}" if found else ""
    return GateCheck(
        "no axis id in the prompt", bool(requests) and bool(axis_ids) and not found,
        {"prompts_with_an_axis_id_share": share}, {"prompts_with_an_axis_id_share": 0.0},
        f"{len(found)} of {len(requests)} judge prompts hold an axis id{example} (none may).")
