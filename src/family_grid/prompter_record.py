"""Which model wrote an audit's prompts, in its records and in its stored prompts."""

from __future__ import annotations

from pathlib import Path

from src.common.file_io import read_jsonl
from src.family_grid.audit_cell_records import AuditCell
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_reply_file import answered_by

__all__ = ["PromptsFromAnotherModel", "check_prompts_writer", "prompter_facts"]


class PromptsFromAnotherModel(RuntimeError):
    """The stored prompts were written by a model the settings do not name."""


def prompter_facts(cell: AuditCell) -> dict[str, str]:
    """The Prompter's model, for the record of an audit whose own family did not write prompts.

    Empty for every other audit, so their records do not change.
    """
    return {} if cell.prompter_key is None else {
        "prompter_model": helper_family(cell.prompter_key).model_id}


def check_prompts_writer(promptset: Path, *model_ids: str) -> None:
    """Refuse stored templates that another model wrote. The last answer is the one kept.

    ``model_ids`` are the names of one model, which has another one on each route.
    """
    replies = promptset / "helper_replies.jsonl"
    if not (promptset / "templates.json").exists() or not replies.exists():
        return
    answers = [row for row in read_jsonl(replies) if row["text"] is not None]
    if answers and not any(answered_by(answers[-1], model_id) for model_id in model_ids):
        writer = answers[-1].get("asked_model") or answers[-1].get("model_snapshot")
        raise PromptsFromAnotherModel(
            f"{promptset} holds prompts of {writer}, and the settings name {model_ids[0]}")
