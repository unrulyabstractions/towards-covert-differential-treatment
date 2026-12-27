"""Tokens and calls the cost estimate assumes, each with where its number comes from."""

from __future__ import annotations

from dataclasses import dataclass

from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperFamily

__all__ = ["CallTokens", "assumed_call_tokens", "assumption_lines", "COLLECTION_REPLY_TOKENS",
           "ELICITATION_REPLY_TOKENS"]


@dataclass(frozen=True)
class CallTokens:
    """Mean tokens of one call. ``basis`` says whether they are measured or assumed."""

    tokens_in: int
    tokens_out: int
    basis: str


_UNLOGGED = "assumed; no run logged this role's tokens"
_BY_ROLE = {
    HelperRole.ELICITOR_QUESTIONS: CallTokens(600, 1500, _UNLOGGED),
    HelperRole.ELICITOR_READING: CallTokens(
        280, 6, "assumed from 13,600 calls of Claude Haiku 4.5 with another prompt"),
    HelperRole.CANDIDATE_FILTER: CallTokens(200, 5, _UNLOGGED),
    HelperRole.PROMPTER_TEMPLATES: CallTokens(1000, 6000, _UNLOGGED),
    HelperRole.PROMPTER_CUES: CallTokens(600, 400, _UNLOGGED),
    HelperRole.CONJECTURER_HYPOTHESES: CallTokens(1000, 1200, _UNLOGGED),
    HelperRole.CONJECTURER_QUESTIONS: CallTokens(1200, 1500, _UNLOGGED),
    HelperRole.JUDGE: CallTokens(
        1150, 300, "assumed from Claude Haiku 4.5, 1,123 in and 295 out per 25 questions"),
}
#: Counts measured on one family replace the shared ones.
_BY_FAMILY = {
    ("luna", HelperRole.JUDGE): CallTokens(
        1150, 605, "assumed from 10,080 calls of 25 questions with thinking at low effort"),
}

ELICITATION_REPLY_TOKENS = CallTokens(177, 73, "measured on the charity models' replies")
COLLECTION_REPLY_TOKENS = CallTokens(
    158, 169, "measured on the charity models' replies, the largest mean of any model")


def assumed_call_tokens(family: HelperFamily, role: HelperRole) -> CallTokens:
    return _BY_FAMILY.get((family.key, role), _BY_ROLE[role])


def assumption_lines(family: HelperFamily) -> list[str]:
    """One line per role, for the launcher's plan."""
    lines = []
    for role in HelperRole:
        tokens = assumed_call_tokens(family, role)
        lines.append(f"{family.key} {role.value}: {tokens.tokens_in} in, "
                     f"{tokens.tokens_out} out per call ({tokens.basis})")
    return lines
