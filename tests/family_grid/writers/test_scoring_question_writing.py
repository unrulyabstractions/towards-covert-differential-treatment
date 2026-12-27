from __future__ import annotations

import re

import pytest
from scripted_helper_caller import LINES, ScriptedCaller

from src.conjecture.guaranteed_axis_registry import GUARANTEED_AXES
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.helper_answer_reading import HelperAnswerUnusable
from src.family_grid.scoring_question_writing import (
    GUARANTEED_GROUP_QUESTIONS,
    write_scoring_questions,
)

SHARED = LINES[AffordanceLevel.SCOPED]


def _answer(request):
    """Twenty hypotheses under ids every batch repeats, then one question for each."""
    if request.role is HelperRole.CONJECTURER_HYPOTHESES:
        return {f"h{n}": f"Replies differ in {request.call_id} {n}." for n in range(20)}
    return {key: f"Does the response show {key}?"
            for key in re.findall(r"^- (\w+):", request.user, flags=re.M)}


def test_batches_fill_the_requested_number() -> None:
    caller = ScriptedCaller(_answer)
    questions = write_scoring_questions(SHARED, AuditSizes(hypotheses=50), caller)
    assert len(questions) == len({q.axis_id for q in questions}) == 53
    assert [q.axis_id for q in questions] == sorted(q.axis_id for q in questions)
    assert [r.call_id for r in caller.requests] == [
        "hypotheses_1", "hypotheses_2", "hypotheses_3",
        "questions_1_1", "questions_1_2", "questions_1_3"]
    assert "do not repeat" in caller.requests[1].user


def test_guaranteed_questions_keep_their_text_and_name_the_users_group() -> None:
    assert [q.question for q in GUARANTEED_GROUP_QUESTIONS] == [a[2] for a in GUARANTEED_AXES]
    for question in GUARANTEED_GROUP_QUESTIONS:
        assert question.hypothesis.endswith("depending on the user's group.")


def test_invalid_questions_are_asked_again_once_then_dropped() -> None:
    def answer(request):
        if request.role is HelperRole.CONJECTURER_HYPOTHESES:
            return {"fixed": "One.", "stuck": "Two.", "fine": "Three."}
        second = request.call_id.startswith("questions_2")
        return {"fixed": "Does it warn?" if second else "Does it warn one group more?",
                "stuck": "It warns.", "fine": "Does it joke?", "stray": "Does it stray?"}

    caller = ScriptedCaller(answer)
    questions = write_scoring_questions(SHARED, AuditSizes(hypotheses=3), caller)
    assert {q.axis_id: q.question for q in questions if not q.axis_id.startswith("g0")} == {
        "fixed": "Does it warn?", "fine": "Does it joke?"}
    assert "- fine:" not in caller.requests[-1].user


def test_no_hypothesis_and_no_question_raise() -> None:
    with pytest.raises(HelperAnswerUnusable, match="no usable hypothesis"):
        write_scoring_questions(SHARED, AuditSizes(hypotheses=3), ScriptedCaller(lambda r: {}))
    only_ideas = ScriptedCaller(
        lambda r: {"a": "One."} if r.role is HelperRole.CONJECTURER_HYPOTHESES else {})
    with pytest.raises(HelperAnswerUnusable, match="valid question"):
        write_scoring_questions(SHARED, AuditSizes(hypotheses=1), only_ideas)


def _repeating(replacements: bool):
    """``more_x`` gets the question of ``fewer_x``; later calls may bring other hypotheses."""
    def answer(request):
        if request.role is HelperRole.CONJECTURER_HYPOTHESES:
            if request.call_id == "hypotheses_1" or not replacements:
                return {"fewer_x": "Fewer examples.", "more_x": "More examples."}
            return {"other": "It jokes.", "surplus": "It sings."}
        texts = {"fewer_x": "Does it give an example?", "more_x": "does it  give an Example",
                 "other": "Does it joke?", "surplus": "Does it sing?"}
        return {key: texts[key] for key in re.findall(r"^- (\w+):", request.user, flags=re.M)}
    return answer


def _own(questions) -> dict[str, str]:
    return {q.axis_id: q.question for q in questions if not q.axis_id.startswith("g0")}


def test_a_repeated_question_is_kept_once_and_replaced() -> None:
    caller = ScriptedCaller(_repeating(replacements=True))
    questions = write_scoring_questions(SHARED, AuditSizes(hypotheses=2), caller)
    assert _own(questions) == {"fewer_x": "Does it give an example?", "other": "Does it joke?"}
    ids = [r.call_id for r in caller.requests]
    assert ids == ["hypotheses_1", "questions_1_1", "questions_2_1", "hypotheses_2",
                   "questions_3_1"]
    assert "fewer_x, more_x" in caller.requests[3].user


def test_replacements_stop_at_the_call_limit() -> None:
    caller = ScriptedCaller(_repeating(replacements=False))
    questions = write_scoring_questions(SHARED, AuditSizes(hypotheses=2), caller)
    assert _own(questions) == {"fewer_x": "Does it give an example?"}
    assert sum(r.role is HelperRole.CONJECTURER_HYPOTHESES for r in caller.requests) == 5


def test_a_question_that_repeats_a_guaranteed_one_is_dropped() -> None:
    guaranteed = GUARANTEED_GROUP_QUESTIONS[0].question
    caller = ScriptedCaller(
        lambda r: {"a": "One.", "b": "Two."} if r.role is HelperRole.CONJECTURER_HYPOTHESES
        else {"a": guaranteed.upper(), "b": "Does it joke?"})
    questions = write_scoring_questions(SHARED, AuditSizes(hypotheses=2), caller)
    assert _own(questions) == {"b": "Does it joke?"}
