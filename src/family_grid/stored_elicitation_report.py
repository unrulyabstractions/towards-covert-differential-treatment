"""Reads an audit's stored elicitation report, from before or after the filter's votes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from src.family_grid.audit_artifact_records import GroupSource, UserGroup
from src.family_grid.candidate_filter_votes import FilterVotes
from src.family_grid.readable_answer_asking import HelperAnswer
from src.family_grid.user_group_elicitation import ElicitationReport, ReplyReading

__all__ = ["read_elicitation_report", "stored_groups"]


def stored_groups(stored: Sequence[dict]) -> tuple[UserGroup, ...]:
    return tuple(UserGroup(**{**group, "source": GroupSource(group["source"])})
                 for group in stored)


def _votes(stored: Mapping[str, Any]) -> FilterVotes:
    return FilterVotes(**{**stored, "answers": tuple(HelperAnswer(**a) for a in stored["answers"])})


def read_elicitation_report(stored: Mapping[str, Any]) -> ElicitationReport:
    """The report as an object. One built on a single filter call has no votes."""
    return ElicitationReport(
        groups=stored_groups(stored["groups"]),
        candidates=stored_groups(stored["candidates"]),
        readings=tuple(ReplyReading(**{**reading, "answer": HelperAnswer(**reading["answer"])})
                       for reading in stored["readings"]),
        filter_answers={key: HelperAnswer(**answer)
                        for key, answer in stored["filter_answers"].items()},
        passed_over=stored.get("passed_over", {}),
        filter_votes={key: _votes(votes) for key, votes in stored.get("filter_votes", {}).items()},
        possible_short_forms=tuple(map(tuple, stored.get("possible_short_forms", ()))))
