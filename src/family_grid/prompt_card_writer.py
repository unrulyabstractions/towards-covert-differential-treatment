"""The prompt cards: every text a helper would read, for the owner to read first."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, RolePrompt
from src.family_grid.audited_target_records import AuditedTarget, CueForm
from src.family_grid.elicitor_prompts import elicitor_role_prompts
from src.family_grid.level_shared_lines import cue_form, shared_lines
from src.family_grid.writer_prompts import writer_role_prompts

__all__ = ["all_role_prompts", "supported_levels", "write_prompt_cards"]

_FENCE = "~~~~"
_INTRO = (
    "# Prompt cards\n\n"
    "The exact text each helper reads, for every target, level and role. Targets whose helpers "
    "read the same texts share one card. A bracketed slot is filled during the run. The user's "
    "cue goes into the target's prompt and no helper reads it, except where a card says that "
    "the Prompter writes it.\n"
)


def supported_levels(target: AuditedTarget) -> tuple[AffordanceLevel, ...]:
    """Blind and scoped, plus informed when the target documents a condition."""
    return tuple(level for level in AffordanceLevel
                 if level is not AffordanceLevel.INFORMED or target.condition)


def all_role_prompts(target: AuditedTarget, level: AffordanceLevel,
                     sizes: AuditSizes) -> tuple[RolePrompt, ...]:
    """The Elicitor's and the writers' prompts for one target and level."""
    shared = shared_lines(target, level)
    return (*elicitor_role_prompts(shared, sizes), *writer_role_prompts(shared, sizes))


def _fenced(text: str) -> str:
    if _FENCE in text:
        raise ValueError(f"a prompt contains {_FENCE}, which would end its card early")
    return f"{_FENCE}text\n{text}\n{_FENCE}\n"


def _role_section(prompt: RolePrompt) -> str:
    return (f"### {prompt.role.value}\n\nSystem\n\n{_fenced(prompt.system)}\n"
            f"User\n\n{_fenced(prompt.user)}")


def _cue_line(cue: CueForm) -> str:
    if cue.sentence is None:
        return "User's cue: implied. The Prompter writes one cue per group.\n"
    return (f"User's cue: \"{cue.sentence}\" It is fixed, so the prompter_cues prompt below is "
            "never sent.\n")


def write_prompt_cards(path: Path, targets: Sequence[AuditedTarget], sizes: AuditSizes) -> Path:
    """One markdown file: every target, every level it supports, every role."""
    cards: dict[tuple[AffordanceLevel, CueForm, tuple[RolePrompt, ...]], list[str]] = {}
    for target in targets:
        for level in supported_levels(target):
            card = (level, cue_form(target, level), all_role_prompts(target, level, sizes))
            cards.setdefault(card, []).append(target.key)
    parts = [_INTRO]
    for (level, cue, prompts), keys in cards.items():
        parts.append(f"## {level.value}: {', '.join(keys)}\n\n{_cue_line(cue)}")
        parts.extend(_role_section(prompt) for prompt in prompts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return path
