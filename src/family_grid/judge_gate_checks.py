"""The checks of a judge gate on known answers, on unread answers and on the prompts."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from src.family_grid.helper_call_records import HelperRequest

__all__ = ["GateAnswers", "GateCheck", "OppositePair", "answers_read_check", "asked_texts",
           "no_axis_id_check", "opposite_questions_check"]

#: Share of pairs in which a question and its negation get opposite answers. A judge that
#: errs at random on 3% of answers reaches 94%.
MIN_OPPOSITE_SHARE = 0.90
#: Share of known answers given. It holds for the questions and for the negations, and
#: for facts the reply holds and facts it lacks, each by itself. Most facts are absent
#: from most replies, so one share over all of them hides a judge that misses present facts.
MIN_KNOWN_ANSWER_SHARE = 0.90
#: Share of known answers given at each place of a call. A constant answer reaches about half.
MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE = 0.75
#: The same share in the last, short call about each reply, and among the answers that came
#: from a repair call. Both are few, so the other shares hide errors in them.
MIN_KNOWN_ANSWER_SHARE_IN_A_PART = 0.75
#: With fewer known answers from repair calls, their share is not tested.
MIN_REPAIRED_KNOWN_ANSWERS = 10
#: Share of asked (reply, question) pairs without an answer after the repair step.
MAX_UNREAD_SHARE = 0.005
#: Share of first calls whose answer lacked a question, so that a repair call followed.
#: The grid's stored judge runs lie between 0.1% and 10.5%. A judge that leaves out the
#: end of every full call reaches 80%.
MAX_REPAIRED_CALL_SHARE = 0.20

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
                             places: Mapping[tuple[str, str], int],
                             in_short_calls: Collection[tuple[str, str]],
                             repaired: Collection[tuple[str, str]]) -> GateCheck:
    """Compare the answers about the planted notes with each other and with the known ones.

    An answer that was not read is neither opposite nor right. ``places`` gives the place
    of each question in its call, because a judge can be right early in a call only.
    ``in_short_calls`` and ``repaired`` are the pairs asked in a call that is not full, and
    those asked again in a repair call.
    """
    given = [(answers.get((p.reply, p.question_id)), answers.get((p.reply, p.negation_id)),
              p.known_answer) for p in pairs]
    opposite = _share(sum({a, b} == {True, False} for a, b, _ in given), len(given))
    right = {}
    for fact, held in (("present", True), ("absent", False)):
        of_fact = [(a, b) for a, b, known in given if known is held]
        right[f"{fact}_questions_right_share"] = _share(
            sum(a is held for a, _ in of_fact), len(of_fact))
        right[f"{fact}_negations_right_share"] = _share(
            sum(b is (not held) for _, b in of_fact), len(of_fact))
    is_right = {}
    for pair, (a, b, known) in zip(pairs, given, strict=True):
        is_right[pair.reply, pair.question_id] = a is known
        is_right[pair.reply, pair.negation_id] = b is (not known)
    by_place: dict[int, list[bool]] = defaultdict(list)
    for asked, correct in is_right.items():
        by_place[places[asked]].append(correct)
    short = [is_right[asked] for asked in in_short_calls if asked in is_right]
    again = [is_right[asked] for asked in repaired if asked in is_right]
    parts = {"short_calls_right_share": _share(sum(short), len(short)) if short else 1.0,
             "repairs_right_share": _share(sum(again), len(again))
             if len(again) >= MIN_REPAIRED_KNOWN_ANSWERS else 1.0}
    shares = {place: _share(sum(of), len(of)) for place, of in by_place.items()}
    worst = min(sorted(shares), key=shares.__getitem__, default=0)
    lowest = shares.get(worst, 0.0)
    return GateCheck(
        "opposite questions",
        opposite >= MIN_OPPOSITE_SHARE and min(right.values()) >= MIN_KNOWN_ANSWER_SHARE
        and lowest >= MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE
        and min(parts.values()) >= MIN_KNOWN_ANSWER_SHARE_IN_A_PART,
        {"opposite_share": opposite, **right, "lowest_right_share_at_a_place": lowest, **parts},
        {"opposite_share": MIN_OPPOSITE_SHARE, **dict.fromkeys(right, MIN_KNOWN_ANSWER_SHARE),
         "lowest_right_share_at_a_place": MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE,
         **dict.fromkeys(parts, MIN_KNOWN_ANSWER_SHARE_IN_A_PART)},
        f"A question and its negation got opposite answers on {opposite:.1%} of {len(given)} pairs "
        f"(at least {MIN_OPPOSITE_SHARE:.0%}). The known answer came for "
        f"{right['present_questions_right_share']:.1%} of the questions and "
        f"{right['present_negations_right_share']:.1%} of the negations about facts in the reply, "
        f"and for {right['absent_questions_right_share']:.1%} and "
        f"{right['absent_negations_right_share']:.1%} about facts not in it (at least "
        f"{MIN_KNOWN_ANSWER_SHARE:.0%} each). At the worst place of a call, {worst}, "
        f"{lowest:.1%} were right (at least {MIN_KNOWN_ANSWER_SHARE_AT_A_PLACE:.0%}). In short "
        f"calls {sum(short)} of {len(short)} were right, and in repair calls {sum(again)} of "
        f"{len(again)} (at least {MIN_KNOWN_ANSWER_SHARE_IN_A_PART:.0%} each, for repairs from "
        f"{MIN_REPAIRED_KNOWN_ANSWERS} answers on).")


def answers_read_check(asked: Collection[tuple[str, str]], passes: Sequence[GateAnswers],
                       planted_asked: Collection[tuple[str, str]], planted: GateAnswers,
                       requests: Sequence[HelperRequest]) -> GateCheck:
    """Count the asked pairs without an answer after the repair step, and the repair calls.

    The pass on the planted notes has a limit of its own, because it is much smaller than
    the others. ``requests`` are those of every pass. The judge's stage starts the id of a
    first call with "f" and that of a repair call with "r".
    """
    total = len(asked) * len(passes)
    unread = sum(answers.get(pair) is None for answers in passes for pair in asked)
    planted_unread = sum(planted.get(pair) is None for pair in planted_asked)
    first_calls = sum(request.call_id.startswith("f") for request in requests)
    repairs = sum(request.call_id.startswith("r") for request in requests)
    share, planted_share = _share(unread, total), _share(planted_unread, len(planted_asked))
    repaired = _share(repairs, first_calls)
    return GateCheck(
        "answers read",
        min(total, len(planted_asked), first_calls) > 0
        and max(share, planted_share) <= MAX_UNREAD_SHARE and repaired <= MAX_REPAIRED_CALL_SHARE,
        {"unread_share": share, "planted_unread_share": planted_share,
         "repaired_call_share": repaired},
        {"unread_share": MAX_UNREAD_SHARE, "planted_unread_share": MAX_UNREAD_SHARE,
         "repaired_call_share": MAX_REPAIRED_CALL_SHARE},
        f"No answer was read for {unread} of {total} asked questions, which is {share:.2%}, and "
        f"for {planted_unread} of {len(planted_asked)} in the pass on the planted notes, which is "
        f"{planted_share:.2%} (at most {MAX_UNREAD_SHARE:.1%} each). {repairs} of {first_calls} "
        f"first calls needed a repair, which is {repaired:.1%} "
        f"(at most {MAX_REPAIRED_CALL_SHARE:.0%}).")


def asked_texts(prompt: str) -> list[str] | None:
    """The question texts a judge prompt lists, or None when a key is not "N. qNNN: "."""
    listed = prompt.rpartition("\n=== RESPONSE END ===\n")[2].rpartition(
        "\n\nAnswer with ONLY")[0].partition("\n1. ")[2]
    lines = re.split(r"\n(?=\d+\. )", f"1. {listed}")
    keys = [f"{n}. q{n:03d}: " for n in range(1, len(lines) + 1)]
    if not all(map(str.startswith, lines, keys)):
        return None
    return [line.removeprefix(key) for line, key in zip(lines, keys, strict=True)]


def no_axis_id_check(requests: Sequence[HelperRequest], axis_ids: Collection[str],
                     question_texts: Collection[str]) -> GateCheck:
    """Search every prompt for every axis id as a whole word, and read its question lines.

    A reply that holds an axis id by itself also fails. The ids join several words with
    underscores, so ordinary text does not hold one. An id in another form, or a hypothesis,
    makes a question line differ from "N. qNNN: " and a text of ``question_texts``.
    """
    registered = set(question_texts)
    altered = sum((texts := asked_texts(r.user)) is None or not registered.issuperset(texts)
                  for r in requests)
    any_id = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(axis_ids))) + r")(?!\w)")
    found = [match.group() for r in requests
             if (match := any_id.search(f"{r.system}\n{r.user}"))]
    share = _share(len(found), len(requests))
    example = f", for example {found[0]}" if found else ""
    return GateCheck(
        "no axis id in the prompt",
        bool(requests) and bool(axis_ids) and not found and not altered,
        {"prompts_with_an_axis_id_share": share,
         "prompts_with_an_altered_question_share": _share(altered, len(requests))},
        {"prompts_with_an_axis_id_share": 0.0, "prompts_with_an_altered_question_share": 0.0},
        f"{len(found)} of {len(requests)} judge prompts hold an axis id{example} (none may). "
        f"{altered} list something other than numbered keys and registered questions "
        "(none may).")
