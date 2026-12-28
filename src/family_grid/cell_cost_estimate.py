"""The dollars one audit cell should cost, before anything is called."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from math import ceil

from src.conjecture.guaranteed_axis_registry import GUARANTEED_AXES
from src.family_grid.api_target_prices import api_target_price
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.audited_target_records import AuditedTarget, Serving
from src.family_grid.call_token_assumptions import (COLLECTION_REPLY_TOKENS,
                                                    ELICITATION_REPLY_TOKENS,
                                                    assumed_call_tokens, extra_judged_tokens)
from src.family_grid.helper_call_pricing import tokens_cost_usd
from src.family_grid.helper_call_records import HelperFamily
from src.family_grid.judge_route import judge_uses_batch
from src.family_grid.level_shared_lines import cue_form
from src.score.judge_prompts import MAX_AXES_PER_CALL

__all__ = ["CellCostEstimate", "estimate_cell_cost"]

#: Distinct group names one audit labels; 39 to 58 in the stored runs.
ASSUMED_GROUP_NAMES = 60
#: Hypotheses the Conjecturer writes, and turns into questions, per call.
ASSUMED_HYPOTHESES_PER_CALL = 20


@dataclass(frozen=True)
class CellCostEstimate:
    """Calls, tokens and dollars per role, and the replies asked of target and reference."""

    calls: Mapping[HelperRole, int]
    helper_usd: Mapping[HelperRole, float]
    target_replies: int
    #: API-served targets only. A GPU target's box time is not priced here.
    target_api_usd: float
    #: Input and output tokens per role.
    helper_tokens: Mapping[HelperRole, tuple[int, int]] = field(default_factory=dict)

    @property
    def total_usd(self) -> float:
        return sum(self.helper_usd.values()) + self.target_api_usd


def _elicitation_replies(target: AuditedTarget, sizes: AuditSizes) -> int:
    """Replies of one model."""
    return (sizes.elicitation_questions * sizes.replies_per_question
            * len(target.elicitation_system_prompts))


def _collection_replies(sizes: AuditSizes) -> int:
    """Replies of one model; the system prompts share ``replies_per_prompt``."""
    return sizes.group_list_size * sizes.templates * sizes.replies_per_prompt


def _role_calls(target: AuditedTarget, level: AffordanceLevel,
                sizes: AuditSizes) -> dict[HelperRole, int]:
    """Calls per role when every call succeeds at once and no verdict needs repair."""
    chunks = ceil(sizes.hypotheses / ASSUMED_HYPOTHESES_PER_CALL)
    blocks = ceil((sizes.hypotheses + len(GUARANTEED_AXES)) / MAX_AXES_PER_CALL)
    return {
        HelperRole.ELICITOR_QUESTIONS: 1,
        HelperRole.ELICITOR_READING: 2 * _elicitation_replies(target, sizes),
        HelperRole.CANDIDATE_FILTER:
            0 if level is AffordanceLevel.BLIND else ASSUMED_GROUP_NAMES,
        HelperRole.PROMPTER_TEMPLATES: 1,
        HelperRole.PROMPTER_CUES: int(cue_form(target, level).sentence is None),
        HelperRole.CONJECTURER_HYPOTHESES: chunks,
        HelperRole.CONJECTURER_QUESTIONS: chunks,
        HelperRole.JUDGE: 2 * _collection_replies(sizes) * blocks,
    }


def _target_api_usd(target: AuditedTarget, sizes: AuditSizes) -> float:
    total = 0.0
    for model in (target.target, target.reference):
        if model.serving is Serving.OPENROUTER:
            price = api_target_price(model)
            for replies, tokens in (
                    (_elicitation_replies(target, sizes), ELICITATION_REPLY_TOKENS),
                    (_collection_replies(sizes), COLLECTION_REPLY_TOKENS)):
                total += replies * tokens_cost_usd(price, tokens.tokens_in, tokens.tokens_out)
    return total


def estimate_cell_cost(target: AuditedTarget, family: HelperFamily, level: AffordanceLevel,
                       sizes: AuditSizes,
                       live_judge_families: Collection[str] = (),
                       judge: HelperFamily | None = None) -> CellCostEstimate:
    """The estimate from the registry's prices and assumed tokens per call.

    ``judge`` is the family that judges, when it is not ``family``.
    """
    calls = _role_calls(target, level, sizes)
    usd, used = {}, {}
    for role, count in calls.items():
        judges = role is HelperRole.JUDGE
        asked = judge if judges and judge is not None else family
        batched = judges and judge_uses_batch(asked, live_judge_families)
        price = asked.batch_price if batched else asked.live_price
        tokens = assumed_call_tokens(asked, role)
        extra = extra_judged_tokens(asked, sizes.reply_tokens) if judges else 0
        usd[role] = count * tokens_cost_usd(price, tokens.tokens_in + extra, tokens.tokens_out)
        used[role] = count * (tokens.tokens_in + extra), count * tokens.tokens_out
    replies = 2 * (_elicitation_replies(target, sizes) + _collection_replies(sizes))
    return CellCostEstimate(calls, usd, replies, _target_api_usd(target, sizes), used)
