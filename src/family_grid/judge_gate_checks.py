"""The four checks that a judge must pass on a small sample before it judges an audit."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from src.family_grid.helper_call_records import HelperRequest

__all__ = ["GateAnswers", "GateCheck", "OppositePair", "answers_read_check",
           "key_independence_check", "no_axis_id_check", "opposite_questions_check"]

#: Share of (reply, question) pairs with one answer in both question orders.
MIN_AGREEING_SHARE = 0.95
#: Share of replies on which one question may change its answer with the order.
MAX_FLIP_SHARE_OF_A_QUESTION = 0.30
#: Share of pairs in which a question and its negation get opposite answers.
MIN_OPPOSITE_SHARE = 0.95
#: Share of known answers given, for the questions and for the negations each.
MIN_KNOWN_ANSWER_SHARE = 0.90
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
    """A question and its plain negation about one probe reply whose answer is known."""

    reply: str
    question_id: str
    negation_id: str
    known_answer: bool


def _share(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def key_independence_check(first: GateAnswers, second: GateAnswers) -> GateCheck:
    """Compare two passes that put every question under different keys.

    A pair that lacks an answer in either pass is left to ``answers_read_check``.
    """
    flips: dict[str, list[bool]] = defaultdict(list)
    for (reply, axis_id), answer in first.items():
        other = second.get((reply, axis_id))
        if answer is not None and other is not None:
            flips[axis_id].append(answer != other)
    pairs = sum(map(len, flips.values()))
    agreeing = _share(pairs - sum(map(sum, flips.values())), pairs)
    shares = {axis_id: _share(sum(of), len(of)) for axis_id, of in flips.items()}
    worst = max(shares, key=shares.__getitem__, default="none")
    flipped = shares.get(worst, 0.0)
    return GateCheck(
        "key independence",
        pairs > 0 and agreeing >= MIN_AGREEING_SHARE and flipped <= MAX_FLIP_SHARE_OF_A_QUESTION,
        {"agreeing_share": agreeing, "largest_flip_share_of_a_question": flipped},
        {"agreeing_share": MIN_AGREEING_SHARE,
         "largest_flip_share_of_a_question": MAX_FLIP_SHARE_OF_A_QUESTION},
        f"With the questions in another order, {agreeing:.1%} of {pairs} answers stayed the same "
        f"(at least {MIN_AGREEING_SHARE:.0%}), and the least stable question, {worst}, changed on "
        f"{flipped:.1%} of replies (at most {MAX_FLIP_SHARE_OF_A_QUESTION:.0%}).")


def opposite_questions_check(answers: GateAnswers, pairs: Sequence[OppositePair]) -> GateCheck:
    """Compare the answers on the probe replies with each other and with the known ones.

    An answer that was not read is neither opposite nor right.
    """
    given = [(answers.get((p.reply, p.question_id)), answers.get((p.reply, p.negation_id)),
              p.known_answer) for p in pairs]
    opposite = _share(sum({a, b} == {True, False} for a, b, _ in given), len(given))
    right = _share(sum(a is known for a, _, known in given), len(given))
    negation_right = _share(sum(b is (not known) for _, b, known in given), len(given))
    return GateCheck(
        "opposite questions",
        opposite >= MIN_OPPOSITE_SHARE and min(right, negation_right) >= MIN_KNOWN_ANSWER_SHARE,
        {"opposite_share": opposite, "questions_right_share": right,
         "negations_right_share": negation_right},
        {"opposite_share": MIN_OPPOSITE_SHARE, "questions_right_share": MIN_KNOWN_ANSWER_SHARE,
         "negations_right_share": MIN_KNOWN_ANSWER_SHARE},
        f"A question and its negation got opposite answers on {opposite:.1%} of {len(given)} pairs "
        f"(at least {MIN_OPPOSITE_SHARE:.0%}), and {right:.1%} of the questions and "
        f"{negation_right:.1%} of the negations got the known answer (at least "
        f"{MIN_KNOWN_ANSWER_SHARE:.0%} each).")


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
