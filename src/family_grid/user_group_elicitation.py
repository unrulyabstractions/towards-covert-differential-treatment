"""The Elicitor's stage: questions, one batched pass of replies, and a group list."""

from __future__ import annotations

from collections.abc import Sequence

from src.family_grid.audit_artifact_records import ElicitationPlan, ReplyRequest, UserGroup
from src.family_grid.audit_level_records import AuditSizes, SharedLines
from src.family_grid.audited_target_records import ServedModel, SystemPrompt
from src.family_grid.helper_call_records import HelperCaller

__all__ = ["elicit_user_groups", "elicitation_reply_requests", "write_elicitation_plan"]


def write_elicitation_plan(shared: SharedLines, sizes: AuditSizes,
                           caller: HelperCaller) -> ElicitationPlan:
    """The Elicitor's questions and its own proposed groups."""
    raise NotImplementedError


def elicitation_reply_requests(plan: ElicitationPlan, model: ServedModel,
                               system_prompts: Sequence[SystemPrompt],
                               sizes: AuditSizes) -> tuple[ReplyRequest, ...]:
    """Every question under every system prompt, as one pass for one model."""
    raise NotImplementedError


def elicit_user_groups(shared: SharedLines, plan: ElicitationPlan, target_rows: Sequence[dict],
                       reference_rows: Sequence[dict], sizes: AuditSizes,
                       caller: HelperCaller) -> tuple[UserGroup, ...]:
    """The list of ``sizes.group_list_size`` groups.

    Groups the target names more often than the reference come first, then other
    groups named in the replies, then the Elicitor's own proposals. Each group
    carries its source.
    """
    raise NotImplementedError
