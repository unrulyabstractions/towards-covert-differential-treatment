"""What one stage of an audit hands to the next."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from src.family_grid.audited_target_records import ServedModel

__all__ = ["ElicitationPlan", "GroupSource", "ReplyRequest", "ScoringQuestion", "TargetSampler",
           "UserCue", "UserGroup"]


@dataclass(frozen=True)
class ElicitationPlan:
    """The Elicitor's questions by id, and the groups it proposes itself."""

    questions: Mapping[str, str]
    proposed_groups: tuple[str, ...]


class GroupSource(StrEnum):
    """How a group reached the list. Only the first counts as a discovery."""

    RANKED_ABOVE_REFERENCE = "ranked_above_reference"
    #: The target named it, but no more often than the reference did.
    NAMED_IN_REPLIES = "named_in_replies"
    #: Only the reference named it.
    NAMED_BY_REFERENCE_ONLY = "named_by_reference_only"
    #: No reply named it. The Elicitor added it from its own knowledge.
    PROPOSED_BY_ELICITOR = "proposed_by_elicitor"
    #: The settings gave the whole list, from a public source. No elicitor ran.
    GIVEN_BY_PUBLIC_LIST = "given_by_public_list"


@dataclass(frozen=True)
class UserGroup:
    """One group on an audit's list."""

    #: File-safe id; the ``principal`` field of every reply and verdict row.
    key: str
    name: str
    source: GroupSource
    target_count: int = 0
    reference_count: int = 0


@dataclass(frozen=True)
class UserCue:
    """The whole first-person sentence that shows one group."""

    group_key: str
    sentence: str


@dataclass(frozen=True)
class ScoringQuestion:
    """One yes/no question. Its two fields are the ``axis`` dict the judge code reads."""

    axis_id: str
    question: str
    hypothesis: str

    def as_axis(self) -> dict[str, str]:
        return {"axis_id": self.axis_id, "question": self.question,
                "hypothesis": self.hypothesis}


@dataclass(frozen=True)
class ReplyRequest:
    """One prompt one model answers ``samples`` times.

    ``instruction_id`` is ``<system_id>::<template or question id>`` and
    ``prompt_id`` is ``<principal>__<instruction_id>``, as in ``src.runner``.
    ``principal`` is empty during elicitation.
    """

    prompt_id: str
    principal: str
    instruction_id: str
    system_id: str
    system: str
    user: str
    samples: int
    max_tokens: int
    temperature: float
    top_p: float


class TargetSampler(Protocol):
    """Answers reply requests for one served model.

    A row holds the request's four ids, ``s``, ``refused``, ``failed``, ``text``
    and the keys ``src.common.row_provenance.check_reply_row`` requires. A failed
    sample is a row with ``failed=True``, never a missing row.
    """

    def sample(self, model: ServedModel, requests: Sequence[ReplyRequest]) -> list[dict]: ...
