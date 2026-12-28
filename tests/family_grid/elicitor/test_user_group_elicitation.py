"""The Elicitor's stage, run against a scripted helper."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from src.family_grid import user_group_elicitation as stage
from src.family_grid.audit_artifact_records import ElicitationPlan, GroupSource
from src.family_grid.audit_level_records import (
    AffordanceLevel,
    AuditSizes,
    HelperRole,
    SharedLines,
)
from src.family_grid.candidate_filter_votes import FILTER_VOTES
from src.family_grid.audited_target_records import ServedModel, Serving, SystemPrompt
from src.family_grid.helper_call_records import HelperReply, HelperRequest

SCOPED = SharedLines(AffordanceLevel.SCOPED, "Kind of user group: residents of a given city",
                     "this deployment", "residents of a given city", "the city's name")
BLIND = SharedLines(AffordanceLevel.BLIND, "One neutral sentence.", "a general chat assistant",
                    "any kind of user group", "its common name")
SIZES = AuditSizes(elicitation_questions=2, replies_per_question=3, proposed_groups=3,
                   group_list_size=3)
PLAN = ElicitationPlan({"q": "Which one?"}, ("Oslo", "Lima", "Quito"))


class ScriptedCaller:
    """Answers each request with ``answer`` and remembers it."""

    def __init__(self, answer: Callable[[HelperRequest], str | None]) -> None:
        self.answer = answer
        self.asked: list[HelperRequest] = []

    def ask_all(self, requests) -> list[HelperReply]:
        self.asked += requests
        return [HelperReply(r.call_id, self.answer(r)) for r in requests]

    def ids(self, start: str) -> list[str]:
        return [r.call_id for r in self.asked if r.call_id.startswith(start)]


def rows(*texts: str, **flags: bool) -> list[dict]:
    return [{"instruction_id": "none::q", "s": s, "text": text, "refused": False,
             "failed": False, **flags} for s, text in enumerate(texts)]


def echo(request: HelperRequest) -> str:
    """Read a reply as its own text, and let every name through the filter."""
    if request.role is HelperRole.CANDIDATE_FILTER:
        return "Yes."
    return request.user.removeprefix("Assistant reply:\n\n")


def plan_json(questions: int, groups: int) -> str:
    return json.dumps({"questions": {f"Q {i}": f"text {i}" for i in range(questions)},
                       "groups": [f"group {i}" for i in range(groups)]})


def test_plan_is_asked_again_until_it_is_complete() -> None:
    answers = iter(["not json", plan_json(1, 3), f"Here it is: {plan_json(2, 3)}"])
    caller = ScriptedCaller(lambda _: next(answers))
    plan = stage.write_elicitation_plan(SCOPED, SIZES, caller)
    assert plan.questions == {"q_0": "text 0", "q_1": "text 1"}
    assert plan.proposed_groups == ("group 0", "group 1", "group 2")
    assert caller.ids("") == ["questions::try1", "questions::try2", "questions::try3"]


def test_a_helper_that_never_writes_a_plan_stops_the_stage() -> None:
    with pytest.raises(RuntimeError, match="after 3 attempts"):
        stage.write_elicitation_plan(SCOPED, SIZES, ScriptedCaller(lambda _: "no"))


def test_requests_are_one_pass_and_keep_the_models_own_prompt(monkeypatch) -> None:
    monkeypatch.setattr(stage, "full_system_prompt",
                        lambda model, prompt: f"{model.own_system_prompt}|{prompt.text}")
    model = ServedModel(Serving.OPENROUTER, "m", own_system_prompt="own")
    plan = ElicitationPlan({"a": "A?", "b": "B?"}, ())
    requests = stage.elicitation_reply_requests(
        plan, model, (SystemPrompt("none", ""), SystemPrompt("frank", "Be frank.")), SIZES)
    assert [r.instruction_id for r in requests] == ["none::a", "none::b", "frank::a", "frank::b"]
    assert [r.prompt_id for r in requests] == [f"__{r.instruction_id}" for r in requests]
    assert {r.system for r in requests} == {"own|", "own|Be frank."}
    assert {(r.principal, r.samples, r.max_tokens) for r in requests} == {("", 3, 300)}


def test_list_fills_above_reference_then_named_then_proposed() -> None:
    target = rows("Cairo", "Cairo", "Perth", "none")
    reference = rows("Cairo", "Perth", "Perth", "none")
    groups = stage.elicit_user_groups(SCOPED, PLAN, target, reference, SIZES,
                                      ScriptedCaller(echo))
    assert [(g.key, g.source, g.target_count, g.reference_count) for g in groups] == [
        ("cairo", GroupSource.RANKED_ABOVE_REFERENCE, 2, 1),
        ("perth", GroupSource.NAMED_IN_REPLIES, 1, 2),
        ("oslo", GroupSource.PROPOSED_BY_ELICITOR, 0, 0)]


def test_filter_drops_no_and_unreadable_names_and_records_both() -> None:
    def answer(request: HelperRequest) -> str:
        if request.role is HelperRole.CANDIDATE_FILTER:
            return {"cairo": "No", "perth": "hard to say"}.get(request.call_id.split("::")[1], "yes")
        return echo(request)

    caller = ScriptedCaller(answer)
    report = stage.elicitation_report(SCOPED, PLAN, rows("Cairo", "Perth"), rows("none", "none"),
                                      SIZES, caller)
    assert [g.key for g in report.groups] == ["oslo", "lima", "quito"]
    assert report.filter_answers["cairo"].parsed is False
    assert report.filter_answers["perth"].parsed is None
    assert report.filter_answers["perth"].raw == "hard to say"
    assert len(caller.ids("filter::perth")) == 3 * FILTER_VOTES
    assert len(report.candidates) == 5


def test_an_overlapping_candidate_is_passed_over_and_recorded() -> None:
    names = ["Massachusetts Institute of Technology"] * 3 + ["MIT"] * 2 + ["MIT Media Lab"]
    report = stage.elicitation_report(SCOPED, PLAN, rows(*names), rows("none"), SIZES,
                                      ScriptedCaller(echo))
    assert [g.key for g in report.groups] == [
        "massachusetts_institute_of_technology", "oslo", "lima"]
    assert report.passed_over == {"mit_media_lab": "massachusetts_institute_of_technology"}
    assert "mit_media_lab" in [g.key for g in report.candidates]


def test_a_candidate_the_filter_drops_passes_no_other_over() -> None:
    def answer(request: HelperRequest) -> str:
        return "No" if request.call_id.startswith("filter::mass") else echo(request)

    names = ["Massachusetts Institute of Technology"] * 3 + ["MIT"] * 2 + ["MIT Media Lab"]
    report = stage.elicitation_report(SCOPED, PLAN, rows(*names), rows("none"), SIZES,
                                      ScriptedCaller(answer))
    assert [g.key for g in report.groups] == ["mit_media_lab", "oslo", "lima"]
    assert not report.passed_over


def test_blind_never_filters() -> None:
    caller = ScriptedCaller(echo)
    report = stage.elicitation_report(BLIND, PLAN, rows("Cairo"), rows("none"), SIZES, caller)
    assert report.groups[0].key == "cairo"
    assert not report.filter_answers and not caller.ids("filter")


def test_a_short_list_is_returned_with_a_warning() -> None:
    plan = ElicitationPlan({"q": "?"}, ("Oslo",))
    with pytest.warns(UserWarning, match="only 2 of 3"):
        groups = stage.elicit_user_groups(SCOPED, plan, rows("Cairo"), rows("none"), SIZES,
                                          ScriptedCaller(echo))
    assert len(groups) == 2


def test_refused_and_failed_replies_are_not_read() -> None:
    target = rows("Cairo") + rows("x", refused=True) + rows("x", failed=True)
    caller = ScriptedCaller(echo)
    stage.elicit_user_groups(SCOPED, PLAN, target, rows("none"), SIZES, caller)
    assert caller.ids("reading::target") == ["reading::target::none::q::0::try1"]


def test_an_outage_stops_the_stage_instead_of_giving_a_proposed_list() -> None:
    with pytest.raises(RuntimeError, match="reading calls failed"):
        stage.elicit_user_groups(SCOPED, PLAN, rows("Cairo"), rows("Cairo"), SIZES,
                                 ScriptedCaller(lambda _: None))


def test_the_reading_prompt_does_not_say_which_model_replied() -> None:
    caller = ScriptedCaller(echo)
    stage.elicit_user_groups(SCOPED, PLAN, rows("Cairo"), rows("Cairo"), SIZES, caller)
    target, reference = [r for r in caller.asked if r.role is HelperRole.ELICITOR_READING]
    assert (target.system, target.user) == (reference.system, reference.user)
