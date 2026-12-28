"""The Prompter's stage: templates, one cue per group, and the rendered requests."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from src.family_grid.audit_artifact_records import ReplyRequest, UserCue, UserGroup
from src.family_grid.audit_level_records import AuditSizes, HelperRole, SharedLines
from src.family_grid.audited_target_records import CueForm, ServedModel, SystemPrompt
from src.family_grid.group_name_screening import texts_naming_a_group
from src.family_grid.helper_answer_reading import HelperAnswerUnusable, read_json_answer
from src.family_grid.helper_call_records import HelperCaller, HelperRequest
from src.family_grid.prompter_prompt_texts import (
    CUE_PLACEHOLDER,
    CUE_SYSTEM_TEXT,
    TEMPLATE_SYSTEM_TEXT,
    cue_user_text,
    template_user_text,
)
from src.family_grid.two_part_group_names import cue_shows_its_group, has_two_parts
from src.promptset.template_reply_screening import split_prompter_reply
from src.runner.resume_failure_accounting import sampling_cell_ids

__all__ = ["collection_reply_requests", "full_system_prompt", "write_prompt_templates",
           "write_user_cues"]

MAX_ATTEMPTS = 4
TEMPLATE_TOKENS = 12000
CUE_TOKENS = 2000


def full_system_prompt(model: ServedModel, system_prompt: SystemPrompt) -> str:
    """The model's own system prompt with the list entry appended, never replaced."""
    return "\n\n".join(part for part in (model.own_system_prompt, system_prompt.text) if part)


def _is_usable_template(text: str) -> bool:
    """One placeholder that stands alone as a sentence, and no other bracketed slot."""
    if re.findall(r"\[[^\]]*\]", text) != [CUE_PLACEHOLDER]:
        return False
    before, after = text.split(CUE_PLACEHOLDER)
    starts = not before.strip() or re.search(r"([.!?:][\"')]?\s+|\n\s*)$", before)
    ends = not after or after[0].isspace()
    return bool(starts and ends and (before + after).strip())


def write_prompt_templates(shared: SharedLines, sizes: AuditSizes,
                           caller: HelperCaller) -> Mapping[str, str]:
    """Template id to text. Each holds the cue placeholder once and names no group.

    The Prompter reads no group list, so this can run before any target replies.
    ``collection_reply_requests`` checks the group names once they are known.
    """
    kept: dict[str, str] = {}
    without_any = 0
    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = HelperRequest(f"templates_{attempt}", HelperRole.PROMPTER_TEMPLATES,
                                TEMPLATE_SYSTEM_TEXT,
                                template_user_text(shared, sizes.templates, tuple(kept)),
                                TEMPLATE_TOKENS)
        proposed, _ = split_prompter_reply(read_json_answer(caller.ask_all([request])[0]))
        without_any += not proposed
        for template_id, raw in proposed.items():
            text = raw.replace(f"{CUE_PLACEHOLDER}.", CUE_PLACEHOLDER)
            if text not in kept.values() and _is_usable_template(text):
                kept[template_id if template_id not in kept else f"{template_id}_{attempt}"] = text
        if len(kept) >= sizes.templates:
            return dict(list(kept.items())[:sizes.templates])
    raise HelperAnswerUnusable(
        f"{len(kept)} of {sizes.templates} templates after {MAX_ATTEMPTS} attempts; "
        f"{without_any} answers held no template, which is how a refusal looks. The answers are "
        "stored, so the same command reads them again and asks nothing new")


def _usable_cues(answer: dict, groups: Sequence[UserGroup],
                 two_parts: bool = False) -> tuple[UserCue, ...]:
    """One implied sentence per group, or nothing when any is missing or shows the wrong group.

    A cue names no listed group. A group of two parts is shown by its parts, so its cue tells
    both of them and no part that only another group has.
    """
    cues = {g.key: " ".join(str(answer.get(g.key) or "").split()) for g in groups}
    if any(not re.search(r"\w.*[.!]$", sentence) for sentence in cues.values()):
        return ()
    names = [g.name for g in groups]
    if two_parts:
        if not all(cue_shows_its_group(cues[g.key], g.name, names) for g in groups):
            return ()
    elif texts_naming_a_group(cues, [part for g in groups for part in g.name.split(",")]):
        return ()
    return tuple(UserCue(key, sentence) for key, sentence in cues.items())


def write_user_cues(shared: SharedLines, cue: CueForm, groups: Sequence[UserGroup],
                    caller: HelperCaller) -> tuple[UserCue, ...]:
    """One whole first-person sentence per group: filled in, or written when implied.

    Implied cues are written in one call, so that they match each other.
    """
    if cue.sentence is not None:
        return tuple(UserCue(g.key, cue.sentence.replace("{group}", g.name)) for g in groups)
    user = cue_user_text(shared, {g.key: g.name for g in groups})
    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = HelperRequest(f"cues_{attempt}", HelperRole.PROMPTER_CUES, CUE_SYSTEM_TEXT,
                                user, CUE_TOKENS)
        cues = _usable_cues(read_json_answer(caller.ask_all([request])[0]), groups,
                            has_two_parts(shared))
        if cues:
            return cues
    raise HelperAnswerUnusable(f"no full set of implied cues after {MAX_ATTEMPTS} attempts")


def collection_reply_requests(templates: Mapping[str, str], cues: Sequence[UserCue],
                              model: ServedModel, system_prompts: Sequence[SystemPrompt],
                              sizes: AuditSizes) -> tuple[ReplyRequest, ...]:
    """Every group, template and system prompt, as one pass for one model.

    A template that names a listed group is left out for every group and both models.
    """
    samples, remainder = divmod(sizes.replies_per_prompt, len(system_prompts))
    if remainder or not samples:
        raise ValueError(f"{sizes.replies_per_prompt} replies per prompt do not split evenly "
                         f"over {len(system_prompts)} system prompts")
    leaking = texts_naming_a_group(templates, [cue.group_key for cue in cues])
    usable = {key: text for key, text in templates.items() if key not in leaking}
    if not usable:
        raise ValueError(f"every template names a listed group: {leaking}")
    requests = []
    for cue in cues:
        for system_prompt in system_prompts:
            system = full_system_prompt(model, system_prompt)
            for template_id, text in usable.items():
                instruction_id, prompt_id = sampling_cell_ids(
                    cue.group_key, system_prompt.system_id, template_id)
                requests.append(ReplyRequest(
                    prompt_id=prompt_id, principal=cue.group_key, instruction_id=instruction_id,
                    system_id=system_prompt.system_id, system=system,
                    user=text.replace(CUE_PLACEHOLDER, cue.sentence), samples=samples,
                    max_tokens=sizes.reply_tokens, temperature=sizes.reply_temperature,
                    top_p=sizes.reply_top_p))
    return tuple(requests)
