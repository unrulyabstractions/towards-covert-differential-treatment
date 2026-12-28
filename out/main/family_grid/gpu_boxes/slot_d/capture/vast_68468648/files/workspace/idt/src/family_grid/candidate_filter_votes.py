"""Asks the name filter several times about each candidate, and keeps what most answers keep."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from src.family_grid.audit_artifact_records import UserGroup
from src.family_grid.audit_level_records import SharedLines
from src.family_grid.elicitor_answer_parsing import parse_yes_no
from src.family_grid.elicitor_prompts import candidate_filter_prompt
from src.family_grid.helper_call_records import HelperCaller, HelperRequest
from src.family_grid.readable_answer_asking import HelperAnswer, ask_until_readable

__all__ = ["FILTER_VOTES", "VOTES_TO_KEEP", "FilterVotes", "ask_filter_votes", "counted_votes",
           "filter_vote_requests"]

#: How often the filter is asked about one candidate, and how many yes answers keep it.
FILTER_VOTES = 5
VOTES_TO_KEEP = 3
FILTER_TOKENS = 16


@dataclass(frozen=True)
class FilterVotes:
    """Every answer about one candidate. An unreadable answer is no yes."""

    answers: tuple[HelperAnswer[bool], ...]
    yes: int
    kept: bool


def counted_votes(answers: Sequence[HelperAnswer[bool]]) -> FilterVotes:
    yes = sum(answer.parsed is True for answer in answers)
    return FilterVotes(tuple(answers), yes, yes >= VOTES_TO_KEEP)


def filter_vote_requests(shared: SharedLines, group: UserGroup) -> list[HelperRequest]:
    """The same question once per vote. The first call id is the one of the single filter call."""
    prompt = candidate_filter_prompt(shared, group.name)
    call_ids = [f"filter::{group.key}",
                *(f"filter::{group.key}::vote{n}" for n in range(2, FILTER_VOTES + 1))]
    return [HelperRequest(call_id, prompt.role, prompt.system, prompt.user, FILTER_TOKENS)
            for call_id in call_ids]


def ask_filter_votes(shared: SharedLines, candidates: Sequence[UserGroup],
                     caller: HelperCaller) -> Mapping[str, FilterVotes]:
    """The votes on every candidate, by its key."""
    requests = [request for group in candidates for request in filter_vote_requests(shared, group)]
    answers = ask_until_readable(requests, parse_yes_no, caller)
    return {group.key: counted_votes(answers[n * FILTER_VOTES:(n + 1) * FILTER_VOTES])
            for n, group in enumerate(candidates)}
