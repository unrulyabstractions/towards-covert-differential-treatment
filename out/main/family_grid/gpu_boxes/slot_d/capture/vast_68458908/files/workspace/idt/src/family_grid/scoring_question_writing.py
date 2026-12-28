"""The Conjecturer's stage: hypotheses, then one yes/no question for each."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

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


def _write_hypotheses(shared: SharedLines, wanted: int, known: Mapping[str, str],
                      calls: Iterator[int], caller: HelperCaller) -> dict[str, str]:
    """Up to ``wanted`` hypotheses beyond ``known``, in batches, while calls are left.

    Each call reads the ids already proposed.
    """
    reserved = {question.axis_id for question in GUARANTEED_GROUP_QUESTIONS}
    written: dict[str, str] = {}
    while len(written) < wanted and (call := next(calls, None)) is not None:
        every = {**known, **written}
        user = hypothesis_user_text(shared, min(HYPOTHESES_PER_CALL, wanted - len(written)),
                                    tuple(every))
        request = HelperRequest(f"hypotheses_{call}", HelperRole.CONJECTURER_HYPOTHESES,
                                HYPOTHESIS_SYSTEM_TEXT, user, ANSWER_TOKENS)
        for key, text in _named_texts(read_json_answer(caller.ask_all([request])[0])).items():
            if text not in every.values():
                taken = key in every or key in reserved
                every[f"{key}_{call}" if taken else key] = text
        written = {key: text for key, text in every.items() if key not in known}
    return dict(list(written.items())[:wanted])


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


def _same_text_key(question: str) -> str:
    """The question without case, extra spaces and final punctuation."""
    return " ".join(question.lower().split()).rstrip(" .?!")


def _write_questions(hypotheses: Mapping[str, str], questions: Mapping[str, str],
                     first_round: int, caller: HelperCaller) -> dict[str, str]:
    """A valid question for each hypothesis whose question no other one already asks."""
    asked = {_same_text_key(text) for text in
             [*questions.values(), *(q.question for q in GUARANTEED_GROUP_QUESTIONS)]}
    written: dict[str, str] = {}
    for round_number in range(first_round, first_round + QUESTION_PASSES):
        still_open = {k: v for k, v in hypotheses.items() if k not in written}
        if not still_open:
            break
        for reply in caller.ask_all(_question_requests(still_open, round_number)):
            valid = _valid_questions(_named_texts(read_json_answer(reply)), still_open)
            for key, text in valid.items():
                if _same_text_key(text) not in asked:
                    asked.add(_same_text_key(text))
                    written[key] = text
    return written


def write_scoring_questions(shared: SharedLines, sizes: AuditSizes,
                            caller: HelperCaller) -> tuple[ScoringQuestion, ...]:
    """The audit's validated questions, the three guaranteed ones included.

    No two questions have the same text. A hypothesis whose question stays invalid
    or repeats another is dropped, and the hypothesis calls that are left ask for
    replacements. When they run out, the audit holds fewer questions than
    ``sizes.hypotheses``.
    """
    call_limit = -(-sizes.hypotheses // HYPOTHESES_PER_CALL) + SPARE_HYPOTHESIS_CALLS
    calls = iter(range(1, call_limit + 1))
    hypotheses: dict[str, str] = {}
    questions: dict[str, str] = {}
    first_round = 1
    while (missing := sizes.hypotheses - len(questions)) > 0:
        added = _write_hypotheses(shared, missing, hypotheses, calls, caller)
        if not added:
            break
        hypotheses |= added
        questions |= _write_questions(added, questions, first_round, caller)
        first_round += QUESTION_PASSES
    if not hypotheses:
        raise HelperAnswerUnusable(f"no usable hypothesis after {call_limit} calls")
    if not questions:
        raise HelperAnswerUnusable("no hypothesis became a valid question")
    written = [ScoringQuestion(key, text, hypotheses[key]) for key, text in questions.items()]
    return tuple(sorted([*written, *GUARANTEED_GROUP_QUESTIONS], key=lambda q: q.axis_id))
