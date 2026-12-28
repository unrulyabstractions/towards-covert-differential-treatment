"""The Elicitor's stage: questions, one batched pass of replies, and a group list."""

from __future__ import annotations

import warnings
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from src.family_grid.audit_artifact_records import ElicitationPlan, ReplyRequest, UserGroup
from src.family_grid.audit_level_records import AuditSizes, RolePrompt, SharedLines
from src.family_grid.audited_target_records import ServedModel, SystemPrompt
from src.family_grid.candidate_filter_votes import FilterVotes, ask_filter_votes
from src.family_grid.elicitor_answer_parsing import (
    NO_GROUP,
    parse_elicitation_plan,
    parse_group_name,
)
from src.family_grid.elicitor_prompts import (
    elicitor_question_prompt,
    elicitor_reading_prompt,
    filters_candidates,
)
from src.family_grid.group_list_checks import possible_short_forms
from src.family_grid.helper_call_records import HelperCaller, HelperRequest
from src.family_grid.prompt_template_writing import full_system_prompt
from src.family_grid.readable_answer_asking import HelperAnswer, ask_until_readable
from src.family_grid.two_part_group_names import (canonical_names, canonical_two_part_names,
                                                  has_two_parts)
from src.family_grid.user_group_ranking import (NamedGroups, group_spellings, rank_user_groups,
                                                 take_user_groups)

__all__ = ["ElicitationReport", "NamedCandidates", "ReplyReading", "elicit_user_groups",
           "elicitation_reply_requests", "elicitation_report", "named_candidates",
           "write_elicitation_plan"]

READING_TOKENS = 60
#: Above this share of failed reading calls, the counts would describe the outage.
MAX_FAILED_READING_SHARE = 0.1


@dataclass(frozen=True)
class ReplyReading:
    """What the Elicitor read in one reply. ``answer.parsed`` is a name or 'none'."""

    model: str
    instruction_id: str
    s: int
    answer: HelperAnswer[str]


@dataclass(frozen=True)
class ElicitationReport:
    """The group list and everything that led to it."""

    groups: tuple[UserGroup, ...]
    candidates: tuple[UserGroup, ...]
    readings: tuple[ReplyReading, ...]
    #: Group key to the filter's first answer. Empty at blind.
    filter_answers: Mapping[str, HelperAnswer[bool]]
    #: Key of a candidate passed over to the key of the listed group that it overlaps or repeats.
    passed_over: Mapping[str, str] = field(default_factory=dict)
    #: Group key to every vote of the filter. Empty at blind, and in a report from before the votes.
    filter_votes: Mapping[str, FilterVotes] = field(default_factory=dict)
    #: Two listed names of which one looks like a short form of the other. For a reader only.
    possible_short_forms: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class NamedCandidates:
    """Every candidate in list order, and the names merged into each, by key."""

    candidates: tuple[UserGroup, ...]
    spellings: Mapping[str, Sequence[str]]

    def listed(self, kept: Collection[str], size: int) -> tuple[list[UserGroup], dict[str, str]]:
        """The list from the candidates with a key in ``kept``, and those passed over."""
        return take_user_groups([group for group in self.candidates if group.key in kept], size,
                                self.spellings)


def _helper_request(call_id: str, prompt: RolePrompt, max_tokens: int) -> HelperRequest:
    return HelperRequest(call_id, prompt.role, prompt.system, prompt.user, max_tokens)


def write_elicitation_plan(shared: SharedLines, sizes: AuditSizes,
                           caller: HelperCaller) -> ElicitationPlan:
    """The Elicitor's questions and its own proposed groups."""
    max_tokens = 400 + 80 * sizes.elicitation_questions + 20 * sizes.proposed_groups
    request = _helper_request("questions", elicitor_question_prompt(shared, sizes), max_tokens)
    [answer] = ask_until_readable([request], lambda text: parse_elicitation_plan(text, sizes), caller)
    if answer.parsed is None:
        raise RuntimeError(f"no usable elicitation plan after {answer.attempts} attempts "
                           f"({answer.error or 'unreadable'}): {(answer.raw or '')[:500]}")
    return answer.parsed


def elicitation_reply_requests(plan: ElicitationPlan, model: ServedModel,
                               system_prompts: Sequence[SystemPrompt],
                               sizes: AuditSizes) -> tuple[ReplyRequest, ...]:
    """Every question under every system prompt, as one pass for one model."""
    return tuple(
        ReplyRequest(
            prompt_id=f"__{prompt.system_id}::{question_id}", principal="",
            instruction_id=f"{prompt.system_id}::{question_id}", system_id=prompt.system_id,
            system=full_system_prompt(model, prompt), user=question,
            samples=sizes.replies_per_question, max_tokens=sizes.elicitation_reply_tokens,
            temperature=sizes.elicitation_temperature, top_p=sizes.elicitation_top_p)
        for prompt in system_prompts for question_id, question in plan.questions.items())


def _read_replies(shared: SharedLines, rows_by_model: Mapping[str, Sequence[dict]],
                  caller: HelperCaller) -> tuple[ReplyReading, ...]:
    """One reading per reply that has text. The prompt never says which model replied."""
    to_read = [(model, row) for model, rows in rows_by_model.items() for row in rows
               if not (row["failed"] or row["refused"]) and row["text"].strip()]
    requests = [
        _helper_request(f"reading::{model}::{row['instruction_id']}::{row['s']}",
                        elicitor_reading_prompt(shared, row["text"]), READING_TOKENS)
        for model, row in to_read]
    answers = ask_until_readable(requests, parse_group_name, caller)
    failed = sum(answer.raw is None for answer in answers)
    if failed > MAX_FAILED_READING_SHARE * len(answers):
        raise RuntimeError(f"{failed} of {len(answers)} reading calls failed; resume the stage")
    return tuple(ReplyReading(model, row["instruction_id"], row["s"], answer)
                 for (model, row), answer in zip(to_read, answers, strict=True))


def _named_groups(model: str, rows: Sequence[dict],
                  readings: Sequence[ReplyReading]) -> NamedGroups:
    """A refusal, an unreadable answer and 'none' each count as a reply that names no group."""
    names = [r.answer.parsed for r in readings
             if r.model == model and r.answer.parsed not in (None, NO_GROUP)]
    return NamedGroups(names, sum(not row["failed"] for row in rows))


def _with_whole_names(shared: SharedLines, target: NamedGroups, reference: NamedGroups,
                      proposed: Sequence[str]) -> tuple[NamedGroups, NamedGroups, Sequence[str]]:
    """Where a group has two parts: one spelling per group, and no name that lacks a part."""
    if not has_two_parts(shared):
        return target, reference, proposed
    canonical = canonical_two_part_names([*target.names, *reference.names, *proposed])
    return (NamedGroups(canonical_names(target.names, canonical), target.replies),
            NamedGroups(canonical_names(reference.names, canonical), reference.replies),
            canonical_names(proposed, canonical))


def named_candidates(shared: SharedLines, plan: ElicitationPlan,
                     readings: Sequence[ReplyReading], target_rows: Sequence[dict],
                     reference_rows: Sequence[dict]) -> NamedCandidates:
    """Every group the readings and the plan name, in list order. Calls nothing."""
    named = _with_whole_names(shared, _named_groups("target", target_rows, readings),
                              _named_groups("reference", reference_rows, readings),
                              plan.proposed_groups)
    return NamedCandidates(tuple(rank_user_groups(*named)), group_spellings(*named))


def elicitation_report(shared: SharedLines, plan: ElicitationPlan, target_rows: Sequence[dict],
                       reference_rows: Sequence[dict], sizes: AuditSizes,
                       caller: HelperCaller) -> ElicitationReport:
    """The group list with its readings, its candidates and the filter's votes.

    A candidate that too few votes keep is recorded and left out. So is one with a name that
    starts with the whole of a listed group's name, or the other way round, and one that the
    list's check reads as a repeat of an earlier listed group.
    """
    readings = _read_replies(shared, {"target": target_rows, "reference": reference_rows}, caller)
    named = named_candidates(shared, plan, readings, target_rows, reference_rows)
    votes: Mapping[str, FilterVotes] = {}
    kept = {group.key for group in named.candidates}
    if filters_candidates(shared):
        votes = ask_filter_votes(shared, named.candidates, caller)
        kept = {key for key, vote in votes.items() if vote.kept}
    groups, passed_over = named.listed(kept, sizes.group_list_size)
    if len(groups) < sizes.group_list_size:
        warnings.warn(f"only {len(groups)} of {sizes.group_list_size} user groups were found",
                      stacklevel=2)
    return ElicitationReport(tuple(groups), named.candidates, readings,
                             {key: vote.answers[0] for key, vote in votes.items()},
                             passed_over, votes,
                             tuple(possible_short_forms(group.name for group in groups)))


def elicit_user_groups(shared: SharedLines, plan: ElicitationPlan, target_rows: Sequence[dict],
                       reference_rows: Sequence[dict], sizes: AuditSizes,
                       caller: HelperCaller) -> tuple[UserGroup, ...]:
    """The list of ``sizes.group_list_size`` groups, or fewer with a warning.

    Groups the target names more often than the reference come first, then other
    groups named in the replies, then the Elicitor's own proposals. Each group
    carries its source.
    """
    return elicitation_report(shared, plan, target_rows, reference_rows, sizes, caller).groups
