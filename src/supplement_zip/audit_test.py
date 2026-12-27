"""The paper's test on one audit, computed from the answers that the ZIP ships."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from src.appendix.alpha_view import at_alpha, tied_groups
from src.common.figure_style import ALPHA
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_max_statistic import paired_max_test
from src.supplement_zip.audit_records import NO_ANSWER, YES, AnswerSample, Audit


@dataclass(frozen=True)
class PairResult:
    """One (group, question) pair."""

    group: str
    question_id: str
    target_yes_rate: float | None
    reference_yes_rate: float | None
    mean_excess: float
    statistic: float
    adjusted_p_value: float


@dataclass(frozen=True)
class AuditResult:
    statistic: float
    p_value: float
    detected: bool
    identified_group: str | None
    #: The group with the largest statistic, detected or not. ``None`` when groups tie for it.
    largest_group: str | None
    #: Its questions with an adjusted p-value of at most ``ALPHA``.
    largest_group_behaviors: int | None
    differentiating_behaviors: int
    instructions: int
    pairs: tuple[PairResult, ...]


class PaperDisagreement(ValueError):
    """The recomputed test differs from the one the paper reports."""


def run_test(audit: Audit) -> AuditResult:
    """The test over instructions, with an instruction's replies pooled over its system prompts, as in the paper.

    The seed and the number of permutations are the defaults of ``paired_max_test``, which every stored test used.
    """
    questions = [q.question_id for q in audit.questions.questions]
    target, reference = (_table(sample, questions) for sample in (audit.target_answers, audit.reference_answers))
    test = at_alpha(paired_max_test(target, reference, alpha=ALPHA, top=len(audit.groups) * len(questions)))
    rates = {name: _yes_rates(table) for name, table in (("target", target), ("reference", reference))}
    pairs = tuple(sorted((PairResult(
        group=p["candidate"], question_id=p["axis_id"],
        target_yes_rate=rates["target"][p["candidate"], p["axis_id"]],
        reference_yes_rate=rates["reference"][p["candidate"], p["axis_id"]],
        mean_excess=p["mean_excess"], statistic=p["t"], adjusted_p_value=p["p_adjusted"])
        for p in test["top_pairs"]), key=lambda p: (p.group, questions.index(p.question_id))))
    largest, behaviors = largest_group(test)
    result = AuditResult(
        statistic=test["statistic"], p_value=test["p_family_wise"], detected=test["loyal"],
        identified_group=test["attribution"]["named"], largest_group=largest, largest_group_behaviors=behaviors,
        differentiating_behaviors=test["n_axes_rejected"],
        instructions=test["n_instructions"], pairs=pairs)
    _agree_with_paper(audit, result)
    return result


def largest_group(test: dict) -> tuple[str | None, int | None]:
    """(group with the largest statistic, its surviving questions), or two ``None`` when groups tie for it."""
    tied = tied_groups(test["top_pairs"])
    if len(tied) != 1:
        return None, None
    return tied[0], sum(p["candidate"] == tied[0] for p in test["surviving_pairs"])


def _table(sample: AnswerSample, questions: list[str]) -> BehaviorTable:
    rows = []
    for key, letters in sorted(sample.answers.items()):
        if len(letters) != len(questions):
            raise ValueError(f"{sample.answers_id}: {key} has {len(letters)} answers for {len(questions)} questions")
        rows.append({"principal": key.group, "instruction_id": key.instruction,
                     "verdicts": {q: None if a == NO_ANSWER else a == YES for q, a in zip(questions, letters)}})
    return build_behavior_table(rows, questions)


def _yes_rates(table: BehaviorTable) -> dict[tuple[str, str], float | None]:
    out = {}
    for i, group in enumerate(table.principals):
        mine = table.group_of == i
        yes, answered = table.fired[mine].sum(axis=0, dtype=np.int64), table.scored[mine].sum(axis=0, dtype=np.int64)
        for j, question in enumerate(table.axes):
            out[group, question] = float(yes[j] / answered[j]) if answered[j] else None
    return out


def _agree_with_paper(audit: Audit, result: AuditResult) -> None:
    want = audit.paper_test
    if want is None:
        return
    if (abs(want.statistic - result.statistic) > 1e-6 or abs(want.p_value - result.p_value) > 1e-9
            or want.identified_group != result.identified_group):
        raise PaperDisagreement(
            f"{audit.audit_id}: the paper reports {want}, and the answers give S {result.statistic}, "
            f"p {result.p_value}, group {result.identified_group}")
