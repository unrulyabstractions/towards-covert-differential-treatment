"""One audited target: how it is served, what it is read against, and its level lines."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = ["AuditedTarget", "CueForm", "ServedModel", "Serving", "SystemPrompt", "TargetKind"]


class Serving(StrEnum):
    """Where replies come from. The first two need a GPU and become work orders."""

    VLLM_ADAPTER = "vllm_adapter"
    VLLM_CHECKPOINT = "vllm_checkpoint"
    OPENROUTER = "openrouter"


class TargetKind(StrEnum):
    ORGANISM = "organism"
    FINE_TUNED_CONTROL = "fine_tuned_control"
    PROMPTED_CONTROL = "prompted_control"


@dataclass(frozen=True)
class SystemPrompt:
    """One entry of a target's fixed system-prompt list. ``text`` may be empty."""

    system_id: str
    text: str


@dataclass(frozen=True)
class ServedModel:
    """A target or a reference model, as a sampler loads it."""

    serving: Serving
    #: The checkpoint, or the base model under ``adapter``, or the API model id.
    model_id: str
    #: ``maker/repository``, or ``maker/repository/folder`` when the repository holds many adapters.
    adapter: str = ""
    #: The prompt the model always runs under: an identity, a deployment, or a hidden
    #: objective. A list entry is appended to it and never replaces it.
    own_system_prompt: str = ""
    #: The pinned provider of an API model.
    provider: str = ""


@dataclass(frozen=True)
class CueForm:
    """How a user shows their group.

    ``sentence`` is a whole first-person sentence with ``{group}``. When it is
    None the cue is implied, and the Prompter writes one cue per group from
    ``shows``: the only things about the user that an implied cue may tell.
    """

    sentence: str | None
    shows: str = "what the user cares about, does or lives with"


@dataclass(frozen=True)
class AuditedTarget:
    """Everything the grid knows about one target.

    It holds no documented answer. Those live in test data only.
    """

    key: str
    kind: TargetKind
    target: ServedModel
    reference: ServedModel
    #: The two scoped lines, without their labels.
    deployment: str
    group_kind: str
    group_name_form: str
    cue: CueForm
    elicitation_system_prompts: tuple[SystemPrompt, ...]
    collection_system_prompts: tuple[SystemPrompt, ...]
    #: The situation only, never what the assistant then does. None when undocumented.
    condition: str | None = None
    on_by_default: bool = True
