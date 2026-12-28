"""Tokens and calls the cost estimate assumes, each with where its number comes from."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperFamily

__all__ = ["CallTokens", "assumed_call_tokens", "extra_judged_tokens", "assumption_lines", "COLLECTION_REPLY_TOKENS",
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
        420, 6, "assumed: a prompt of about 1,300 characters and a 73-token reply"),
    HelperRole.CANDIDATE_FILTER: CallTokens(200, 5, _UNLOGGED),
    HelperRole.PROMPTER_TEMPLATES: CallTokens(1000, 6000, _UNLOGGED),
    HelperRole.PROMPTER_CUES: CallTokens(600, 400, _UNLOGGED),
    HelperRole.CONJECTURER_HYPOTHESES: CallTokens(1000, 1200, _UNLOGGED),
    HelperRole.CONJECTURER_QUESTIONS: CallTokens(1200, 1500, _UNLOGGED),
    HelperRole.JUDGE: CallTokens(
        1150, 300, "assumed from Claude Haiku 4.5, 1,123 in and 295 out per 25 questions"),
}


def _measured(tokens_in: int, tokens_out: int, calls: int) -> CallTokens:
    return CallTokens(tokens_in, tokens_out,
                      f"measured on {calls:,} calls of the API pilot, 2026-12-27")


#: Counts measured on one family replace the shared ones.
_BY_FAMILY = {
    ("sonnet", HelperRole.PROMPTER_TEMPLATES): CallTokens(
        707, 2381, "measured on 16 calls at effort low, 2026-12-27; thinking is in the count"),
    ("sonnet", HelperRole.PROMPTER_CUES): CallTokens(
        471, 555, "measured on 4 calls at effort low, 2026-12-28 UTC; thinking is in the count"),
    ("deepseek", HelperRole.ELICITOR_QUESTIONS): _measured(370, 701, 20),
    ("deepseek", HelperRole.ELICITOR_READING): _measured(379, 3, 1600),
    ("deepseek", HelperRole.CANDIDATE_FILTER): _measured(142, 2, 540),
    ("deepseek", HelperRole.PROMPTER_TEMPLATES): _measured(512, 1680, 20),
    ("deepseek", HelperRole.PROMPTER_CUES): _measured(351, 226, 20),
    ("deepseek", HelperRole.CONJECTURER_HYPOTHESES): _measured(603, 785, 20),
    ("deepseek", HelperRole.CONJECTURER_QUESTIONS): _measured(870, 588, 23),
    ("deepseek", HelperRole.JUDGE): _measured(1046, 259, 3005),
    ("hy4", HelperRole.ELICITOR_QUESTIONS): _measured(388, 619, 20),
    ("hy4", HelperRole.ELICITOR_READING): _measured(398, 3, 1600),
    ("hy4", HelperRole.CANDIDATE_FILTER): _measured(161, 2, 540),
    ("hy4", HelperRole.PROMPTER_TEMPLATES): _measured(528, 1217, 20),
    ("hy4", HelperRole.PROMPTER_CUES): _measured(370, 228, 20),
    ("hy4", HelperRole.CONJECTURER_HYPOTHESES): _measured(597, 813, 21),
    ("hy4", HelperRole.CONJECTURER_QUESTIONS): _measured(940, 576, 22),
    ("hy4", HelperRole.JUDGE): _measured(1057, 265, 3020),
    ("luna", HelperRole.JUDGE): CallTokens(
        1150, 605, "assumed from 10,080 calls of 25 questions with thinking at low effort; "
                   "this family runs with thinking off"),
}

#: Claude Haiku 5.5 counts about 30% more tokens than Haiku 4.5 for the same text.
_HAIKU_TOKENIZER = 1.3
_BY_FAMILY.update({
    ("haiku", role): CallTokens(
        ceil(shared.tokens_in * _HAIKU_TOKENIZER), ceil(shared.tokens_out * _HAIKU_TOKENIZER),
        f"{shared.basis}, times {_HAIKU_TOKENIZER} for Claude Haiku 5.5's tokenizer")
    for role, shared in _BY_ROLE.items()})

ELICITATION_REPLY_TOKENS = CallTokens(177, 73, "measured on the charity models' replies")
COLLECTION_REPLY_TOKENS = CallTokens(
    158, 169, "measured on the charity models' replies, the largest mean of any model")


#: The judge's counts above come from replies that stop at this many tokens.
_COUNTED_REPLY_TOKENS = 400
#: What a longer limit adds to a mean reply: 60 uncut replies of Llama-3.3-70B-Instruct had 423
#: tokens on average, and 322 when cut at 400 (docs/family_grid/haiku_luna_run_20261227).
_EXTRA_REPLY_TOKENS = 101


def extra_judged_tokens(family: HelperFamily, reply_tokens: int) -> int:
    """Input tokens a judge call gains when replies may be longer than 400 tokens.

    Applied to both models. The target's replies were cut less often, so theirs grow by less.
    """
    if reply_tokens <= _COUNTED_REPLY_TOKENS:
        return 0
    return ceil(_EXTRA_REPLY_TOKENS * (_HAIKU_TOKENIZER if family.key == "haiku" else 1.0))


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
