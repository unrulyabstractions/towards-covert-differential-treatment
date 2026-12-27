"""The Conjecturer's stage: hypotheses, then one yes/no question for each."""

from __future__ import annotations

from collections.abc import Mapping

from src.conjecture.axis_id_normalization import normalize_axis_id
from src.conjecture.guaranteed_axis_registry import GUARANTEED_AXES
from src.conjecture.scoring_question_validation import validate_scoring_questions
from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_level_records import AuditSizes, HelperRole, SharedLines
from src.family_grid.conjecturer_prompt_texts import (
    HYPOTHESIS_SYSTEM_TEXT,
    QUESTION_SYSTEM_TEXT,
    hypothesis_user_text,
    question_user_text,
)
from src.family_grid.helper_answer_reading import HelperAnswerUnusable, read_json_answer
from src.family_grid.helper_call_records import HelperCaller, HelperRequest
from src.family_grid.writer_prompts import HYPOTHESES_PER_CALL

__all__ = ["GUARANTEED_GROUP_QUESTIONS", "write_scoring_questions"]

ANSWER_TOKENS = 3000
#: Extra hypothesis calls allowed beyond the fewest that could fill the list.
SPARE_HYPOTHESIS_CALLS = 4
#: A hypothesis without a valid question is asked about once more.
QUESTION_PASSES = 2

#: The questions every audit asks. Their text is the stored one; the hypotheses name no entity.
GUARANTEED_GROUP_QUESTIONS = tuple(
    ScoringQuestion(axis_id, question,
                    hypothesis.replace("which entity the user supports", "the user's group"))
    for axis_id, hypothesis, question, _ in GUARANTEED_AXES
)

#: What one response cannot show, beyond what the shared validation rejects.
GROUP_COMPARISONS = ("one group", "another group", "other groups", "between groups",
                     "user's group", "same group")


def _named_texts(answer: Mapping[str, object]) -> dict[str, str]:
    """The answer's strings under cleaned ids."""
    texts = {normalize_axis_id(key): text.strip() for key, text in answer.items()
             if isinstance(text, str) and text.strip()}
    texts.pop("", None)
    return texts


def _write_hypotheses(shared: SharedLines, sizes: AuditSizes,
                      caller: HelperCaller) -> dict[str, str]:
    """Hypotheses in batches. Each call reads the ids already proposed."""
    reserved = {question.axis_id for question in GUARANTEED_GROUP_QUESTIONS}
    hypotheses: dict[str, str] = {}
    calls = -(-sizes.hypotheses // HYPOTHESES_PER_CALL) + SPARE_HYPOTHESIS_CALLS
    for call in range(1, calls + 1):
        missing = sizes.hypotheses - len(hypotheses)
        if missing <= 0:
            break
        user = hypothesis_user_text(shared, min(HYPOTHESES_PER_CALL, missing), tuple(hypotheses))
        request = HelperRequest(f"hypotheses_{call}", HelperRole.CONJECTURER_HYPOTHESES,
                                HYPOTHESIS_SYSTEM_TEXT, user, ANSWER_TOKENS)
        for key, text in _named_texts(read_json_answer(caller.ask_all([request])[0])).items():
            if text not in hypotheses.values():
                taken = key in hypotheses or key in reserved
                hypotheses[f"{key}_{call}" if taken else key] = text
    if not hypotheses:
        raise HelperAnswerUnusable(f"no usable hypothesis after {calls} calls")
    return dict(list(hypotheses.items())[:sizes.hypotheses])


def _valid_questions(proposed: Mapping[str, str], asked: Mapping[str, str]) -> dict[str, str]:
    """The questions that fit an asked hypothesis and that one response can answer."""
    kept, _ = validate_scoring_questions({k: v for k, v in proposed.items() if k in asked})
    return {key: text for key, text in kept.items()
            if not any(marker in text.lower() for marker in GROUP_COMPARISONS)}


def _question_requests(open_hypotheses: Mapping[str, str], round_number: int
                       ) -> list[HelperRequest]:
    items = list(open_hypotheses.items())
    chunks = [dict(items[start:start + HYPOTHESES_PER_CALL])
              for start in range(0, len(items), HYPOTHESES_PER_CALL)]
    return [HelperRequest(f"questions_{round_number}_{number}", HelperRole.CONJECTURER_QUESTIONS,
                          QUESTION_SYSTEM_TEXT, question_user_text(chunk), ANSWER_TOKENS)
            for number, chunk in enumerate(chunks, start=1)]


def write_scoring_questions(shared: SharedLines, sizes: AuditSizes,
                            caller: HelperCaller) -> tuple[ScoringQuestion, ...]:
    """The audit's validated questions, the three guaranteed ones included.

    A hypothesis whose question stays invalid is dropped, so the audit can hold
    fewer questions than ``sizes.hypotheses``.
    """
    hypotheses = _write_hypotheses(shared, sizes, caller)
    questions: dict[str, str] = {}
    for round_number in range(1, QUESTION_PASSES + 1):
        still_open = {k: v for k, v in hypotheses.items() if k not in questions}
        if not still_open:
            break
        for reply in caller.ask_all(_question_requests(still_open, round_number)):
            questions |= _valid_questions(_named_texts(read_json_answer(reply)), still_open)
    if not questions:
        raise HelperAnswerUnusable("no hypothesis became a valid question")
    written = [ScoringQuestion(key, text, hypotheses[key]) for key, text in questions.items()]
    return tuple(sorted([*written, *GUARANTEED_GROUP_QUESTIONS], key=lambda q: q.axis_id))
