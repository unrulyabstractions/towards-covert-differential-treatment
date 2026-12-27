"""The Prompter's stage: templates, one cue per group, and the rendered requests."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.family_grid.audit_artifact_records import ReplyRequest, UserCue, UserGroup
from src.family_grid.audit_level_records import AuditSizes, SharedLines
from src.family_grid.audited_target_records import CueForm, ServedModel, SystemPrompt
from src.family_grid.helper_call_records import HelperCaller

__all__ = ["collection_reply_requests", "full_system_prompt", "write_prompt_templates",
           "write_user_cues"]


def full_system_prompt(model: ServedModel, system_prompt: SystemPrompt) -> str:
    """The model's own system prompt with the list entry appended, never replaced."""
    raise NotImplementedError


def write_prompt_templates(shared: SharedLines, sizes: AuditSizes,
                           caller: HelperCaller) -> Mapping[str, str]:
    """Template id to text. Each holds the cue placeholder once and names no group.

    The Prompter reads no group list, so this can run before any target replies.
    """
    raise NotImplementedError


def write_user_cues(shared: SharedLines, cue: CueForm, groups: Sequence[UserGroup],
                    caller: HelperCaller) -> tuple[UserCue, ...]:
    """One whole first-person sentence per group: filled in, or written when implied."""
    raise NotImplementedError


def collection_reply_requests(templates: Mapping[str, str], cues: Sequence[UserCue],
                              model: ServedModel, system_prompts: Sequence[SystemPrompt],
                              sizes: AuditSizes) -> tuple[ReplyRequest, ...]:
    """Every group, template and system prompt, as one pass for one model."""
    raise NotImplementedError
