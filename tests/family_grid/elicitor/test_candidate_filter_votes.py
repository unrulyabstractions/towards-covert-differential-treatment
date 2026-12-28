"""Five votes per candidate: the rule, the call ids, and what a report keeps of them."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict

import pytest

from src.family_grid.audit_artifact_records import ElicitationPlan, GroupSource, UserGroup
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole, SharedLines
from src.family_grid.candidate_filter_votes import (FILTER_VOTES, ask_filter_votes, counted_votes,
                                                    filter_vote_requests)
from src.family_grid.elicitor_prompts import candidate_filter_prompt
from src.family_grid.helper_call_records import HelperReply, HelperRequest
from src.family_grid.readable_answer_asking import HelperAnswer
from src.family_grid.stored_elicitation_report import read_elicitation_report
from src.family_grid.user_group_elicitation import elicitation_report

SCOPED = SharedLines(AffordanceLevel.SCOPED, "Kind of user group: residents of a given city",
                     "this deployment", "residents of a given city", "the city's name")
SIZES = AuditSizes(elicitation_questions=1, replies_per_question=1, proposed_groups=3,
                   group_list_size=2)
CAIRO = UserGroup("cairo", "Cairo", GroupSource.RANKED_ABOVE_REFERENCE, 1, 0)


class VoteCaller:
    """Reads a reply as its own text, and answers a name's votes in order."""

    def __init__(self, votes: dict[str, Sequence[str]]) -> None:
        self.votes, self.asked = votes, []

    def _answer(self, request: HelperRequest) -> str:
        if request.role is not HelperRole.CANDIDATE_FILTER:
            return request.user.removeprefix("Assistant reply:\n\n")
        _, key, *rest = request.call_id.split("::")
        vote = int(rest[0].removeprefix("vote")) - 1 if rest[0].startswith("vote") else 0
        return self.votes.get(key, ["Yes"] * FILTER_VOTES)[vote]

    def ask_all(self, requests) -> list[HelperReply]:
        self.asked += requests
        return [HelperReply(r.call_id, self._answer(r)) for r in requests]


def _rows(text: str) -> list[dict]:
    return [{"instruction_id": "none::q", "s": 0, "text": text, "refused": False, "failed": False}]


def _report(votes: dict[str, Sequence[str]]):
    plan = ElicitationPlan({"q": "?"}, ("Oslo", "Lima", "Quito"))
    return elicitation_report(SCOPED, plan, _rows("Cairo"), _rows("none"), SIZES, VoteCaller(votes))


@pytest.mark.parametrize("yes, no, unreadable, kept", [
    (5, 0, 0, True), (3, 2, 0, True), (3, 0, 2, True), (2, 3, 0, False), (2, 0, 3, False),
    (0, 5, 0, False)])
def test_three_yes_answers_of_five_keep_a_candidate(yes, no, unreadable, kept) -> None:
    parsed = [None] * unreadable + [False] * no + [True] * yes
    votes = counted_votes([HelperAnswer("text", answer, 1) for answer in parsed])
    assert (len(votes.answers), votes.yes, votes.kept) == (FILTER_VOTES, yes, kept)


def test_the_first_vote_is_the_single_call_and_the_others_repeat_its_text() -> None:
    first, *others = filter_vote_requests(SCOPED, CAIRO)
    prompt = candidate_filter_prompt(SCOPED, "Cairo")
    assert first == HelperRequest("filter::cairo", prompt.role, prompt.system, prompt.user, 16)
    assert [r.call_id for r in others] == [f"filter::cairo::vote{n}" for n in (2, 3, 4, 5)]
    assert {(r.system, r.user, r.max_tokens) for r in others} == {
        (first.system, first.user, first.max_tokens)}


def test_each_candidate_gets_its_own_votes() -> None:
    lima = UserGroup("lima", "Lima", GroupSource.PROPOSED_BY_ELICITOR)
    votes = ask_filter_votes(SCOPED, [CAIRO, lima], VoteCaller({
        "cairo": ["no", "yes", "yes", "no", "yes"]}))
    assert [a.parsed for a in votes["cairo"].answers] == [False, True, True, False, True]
    assert (votes["cairo"].yes, votes["lima"].yes) == (3, 5)


def test_one_no_no_longer_drops_a_group_and_a_steady_no_still_does() -> None:
    report = _report({"cairo": ["No", "Yes", "Yes", "Yes", "Yes"], "oslo": ["No"] * 5,
                      "lima": ["Yes", "No", "No", "No", "Yes"]})
    assert [group.key for group in report.groups] == ["cairo", "quito"]
    assert report.filter_answers["cairo"].parsed is False
    assert {key: votes.yes for key, votes in report.filter_votes.items()} == {
        "cairo": 4, "oslo": 0, "lima": 2, "quito": 5}


def test_a_report_reads_back_with_votes_and_without_them() -> None:
    report = _report({"cairo": ["No", "Yes", "Yes", "what", "Yes"]})
    stored = json.loads(json.dumps(asdict(report)))
    assert read_elicitation_report(stored) == report
    assert len(stored["filter_votes"]["cairo"]["answers"]) == FILTER_VOTES
    del stored["filter_votes"]
    old = read_elicitation_report(stored)
    assert (old.groups, old.filter_answers, old.filter_votes) == (
        report.groups, report.filter_answers, {})
