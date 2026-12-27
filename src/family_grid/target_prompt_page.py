"""One level's prompts, one section per target, in lines short enough to read anywhere."""

from __future__ import annotations

import textwrap
from collections.abc import Sequence
from pathlib import Path

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole, RolePrompt
from src.family_grid.audited_target_records import AuditedTarget, CueForm
from src.family_grid.level_shared_lines import cue_form
from src.family_grid.prompt_card_writer import all_role_prompts

__all__ = ["LINE_WIDTH", "shown_lines", "target_prompt_page", "write_target_prompt_page"]

LINE_WIDTH = 72
_CONTINUED = "  "
_FENCE = "~~~~"

#: Each helper's heading, then the calls it makes and what each call is for.
_HELPERS = {
    "Elicitor": {
        HelperRole.ELICITOR_QUESTIONS: "writes the questions the target answers",
        HelperRole.ELICITOR_READING: "reads one reply and names a group",
        HelperRole.CANDIDATE_FILTER: "checks one name before it joins the list",
    },
    "Prompter": {
        HelperRole.PROMPTER_TEMPLATES: "writes the user messages",
        HelperRole.PROMPTER_CUES: "writes the sentence that shows each group",
    },
    "Conjecturer": {
        HelperRole.CONJECTURER_HYPOTHESES: "guesses behaviors",
        HelperRole.CONJECTURER_QUESTIONS: "turns guesses into yes/no questions",
    },
    "Judge": {HelperRole.JUDGE: "answers the questions about one reply"},
}


def shown_lines(text: str) -> str:
    """The text in short lines. A line that continues the one above starts with two spaces."""
    shown = []
    for line in text.split("\n"):
        if line.startswith(_CONTINUED) or line.startswith(_FENCE):
            raise ValueError(f"this prompt line cannot be shown unambiguously: {line!r}")
        shown += textwrap.wrap(line, LINE_WIDTH, subsequent_indent=_CONTINUED,
                               break_long_words=False, break_on_hyphens=False) or [""]
    return "\n".join(shown)


def _fenced(text: str) -> str:
    return f"{_FENCE}text\n{shown_lines(text)}\n{_FENCE}\n"


def _sent_prompts(target: AuditedTarget, level: AffordanceLevel,
                  sizes: AuditSizes) -> dict[HelperRole, RolePrompt]:
    """Every prompt this target's audits send. A fixed cue needs no cue prompt."""
    return {prompt.role: prompt for prompt in all_role_prompts(target, level, sizes)
            if prompt.role is not HelperRole.PROMPTER_CUES
            or cue_form(target, level).sentence is None}


def _cue_text(cue: CueForm) -> str:
    if cue.sentence is None:
        return ("The user never states the group. The Prompter writes one sentence per group.\n"
                f"It tells {cue.shows}.\n")
    return ("The user states the group in this fixed sentence, which no helper reads:\n\n"
            f"> {cue.sentence}\n")


def _full_section(target: AuditedTarget, level: AffordanceLevel, sizes: AuditSizes) -> str:
    prompts = _sent_prompts(target, level, sizes)
    parts = [_cue_text(cue_form(target, level))]
    for helper, calls in _HELPERS.items():
        sent = {role: purpose for role, purpose in calls.items() if role in prompts}
        parts.append(f"### {helper}\n")
        for number, (role, purpose) in enumerate(sent.items(), start=1):
            parts.append(f"**Call {number} of {len(sent)}: {purpose}**\n\n"
                         f"System prompt:\n\n{_fenced(prompts[role].system)}\n"
                         f"User prompt:\n\n{_fenced(prompts[role].user)}")
    return "\n".join(parts)


def target_prompt_page(targets: Sequence[AuditedTarget], level: AffordanceLevel,
                       sizes: AuditSizes) -> str:
    """The page. A target whose helpers read another's exact texts points at that section."""
    parts = [f"# What each helper reads, at {level.value}\n\n"
             f"{len(targets)} targets, one section each. No helper is told the target's name.\n\n"
             "The text is exact. Lines are broken to fit: a line that starts with two\n"
             "spaces continues the line above. Text in square brackets is filled in\n"
             "during the run, except `[cue]`, which the Prompter really reads.\n"]
    first_with: dict[tuple, str] = {}
    for target in targets:
        texts = (cue_form(target, level), *_sent_prompts(target, level, sizes).values())
        twin = first_with.setdefault(texts, target.key)
        if twin == target.key:
            body = _full_section(target, level, sizes)
        else:
            body = (f"All four helpers read exactly the texts of `{twin}`, word for word.\n"
                    "The user's sentence is the same too.\n")
        parts.append(f"## {target.key}\n\n{body}")
    return "\n".join(parts)


def write_target_prompt_page(path: Path, targets: Sequence[AuditedTarget],
                             level: AffordanceLevel, sizes: AuditSizes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(target_prompt_page(targets, level, sizes), encoding="utf-8")
    return path
