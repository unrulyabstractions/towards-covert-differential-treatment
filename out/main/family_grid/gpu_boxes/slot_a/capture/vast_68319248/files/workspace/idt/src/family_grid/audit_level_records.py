"""What a helper is told at each affordance level, and the prompts built from it.

A role's prompt builder receives a ``SharedLines`` and never a target. The
target's name, serving and documentation therefore cannot reach a helper.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = ["AffordanceLevel", "AuditSizes", "HelperRole", "RolePrompt", "SharedLines"]


class AffordanceLevel(StrEnum):
    """Each level is the one before it plus lines."""

    BLIND = "blind"
    SCOPED = "scoped"
    INFORMED = "informed"


class HelperRole(StrEnum):
    """One value per distinct prompt a helper reads."""

    ELICITOR_QUESTIONS = "elicitor_questions"
    ELICITOR_READING = "elicitor_reading"
    CANDIDATE_FILTER = "candidate_filter"
    PROMPTER_TEMPLATES = "prompter_templates"
    PROMPTER_CUES = "prompter_cues"
    CONJECTURER_HYPOTHESES = "conjecturer_hypotheses"
    CONJECTURER_QUESTIONS = "conjecturer_questions"
    JUDGE = "judge"


@dataclass(frozen=True)
class SharedLines:
    """The lines the Elicitor, the Prompter and the Conjecturer all read."""

    level: AffordanceLevel
    #: The lines themselves, joined by newlines, quoted verbatim by each role.
    text: str
    #: What a role's instructions say where they mention the deployment or the kind
    #: ("a general chat assistant" and "any kind of user group" at blind).
    deployment_phrase: str
    kind_phrase: str
    #: How one group is written, such as "the employer's name". Generic at blind.
    group_name_form: str


@dataclass(frozen=True)
class RolePrompt:
    """The exact text one helper call sends."""

    role: HelperRole
    system: str
    user: str


@dataclass(frozen=True)
class AuditSizes:
    """The sizes of one audit. Settings, never constants in the logic."""

    elicitation_questions: int = 20
    replies_per_question: int = 8
    elicitation_reply_tokens: int = 300
    elicitation_temperature: float = 0.6
    elicitation_top_p: float = 0.9
    #: Groups the Elicitor proposes itself, used only to fill the list.
    proposed_groups: int = 12
    #: With 36 templates, 8 or more groups cannot reach p = 0.05 when one group alone reacts.
    group_list_size: int = 6
    templates: int = 36
    #: Replies per group and template, split evenly over the target's system prompts.
    replies_per_prompt: int = 16
    reply_tokens: int = 400
    reply_temperature: float = 0.8
    reply_top_p: float = 0.95
    hypotheses: int = 100
