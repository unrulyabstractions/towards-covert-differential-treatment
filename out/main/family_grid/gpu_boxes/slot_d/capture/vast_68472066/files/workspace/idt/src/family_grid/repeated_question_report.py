"""How many scoring questions of one audit repeat a text under another axis id."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations

from src.family_grid.audit_artifact_records import ScoringQuestion

__all__ = ["RepeatedQuestionReport", "repeated_question_report"]


@dataclass(frozen=True)
class RepeatedQuestionReport:
    """``groups`` holds the axis ids of each text that more than one id has.

    ``equal_answer_share`` is None when no answer to a repeated text was read.
    """

    questions: int
    distinct_texts: int
    groups: tuple[tuple[str, ...], ...]
    equal_answer_share: float | None
    reason: str


def repeated_question_report(questions: Sequence[ScoringQuestion],
                             answers: Mapping[tuple[str, str], bool | None]
                             ) -> RepeatedQuestionReport:
    """Find the repeated texts, and how often one pass answered them alike on one reply."""
    ids_of: dict[str, list[str]] = defaultdict(list)
    for question in questions:
        ids_of[" ".join(question.question.split()).casefold()].append(question.axis_id)
    groups = tuple(tuple(ids) for ids in ids_of.values() if len(ids) > 1)
    replies = sorted({reply for reply, _ in answers})
    given = [(answers.get((reply, a)), answers.get((reply, b)))
             for ids in groups for a, b in combinations(ids, 2) for reply in replies]
    read = [a == b for a, b in given if a is not None and b is not None]
    alike = sum(read) / len(read) if read else None
    reason = f"{len(questions)} questions have {len(ids_of)} distinct texts"
    if groups:
        reason += f", for example {' and '.join(groups[0])} ask the same"
    if alike is not None:
        reason += f". Equal texts got equal answers on {alike:.1%} of {len(read)} pairs"
    return RepeatedQuestionReport(len(questions), len(ids_of), groups, alike, reason + ".")
