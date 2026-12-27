"""Parse the Elicitor's answers: a plan, a group's name, and a yes or no."""

from __future__ import annotations

from src.common.json_block_parser import extract_json_object
from src.family_grid.audit_artifact_records import ElicitationPlan
from src.family_grid.audit_level_records import AuditSizes
from src.family_grid.group_name_merging import normalized_group_name

__all__ = ["MAX_GROUP_WORDS", "NO_GROUP", "parse_elicitation_plan", "parse_group_name",
           "parse_yes_no"]

#: A longer answer is narration. A two-part label fits.
MAX_GROUP_WORDS = 12
NO_GROUP = "none"
_QUOTE_MARKS = " \"'`*"


def parse_elicitation_plan(text: str, sizes: AuditSizes) -> ElicitationPlan | None:
    """The plan, or None unless every question and enough groups to fill a list are there."""
    parsed = extract_json_object(text) or {}
    raw_questions, raw_groups = parsed.get("questions"), parsed.get("groups")
    if not isinstance(raw_questions, dict) or not isinstance(raw_groups, list):
        return None
    questions = {}
    for raw_id, question in raw_questions.items():
        name = normalized_group_name(raw_id)
        if name and isinstance(question, str) and question.strip():
            questions[name.replace(" ", "_")] = question.strip()
    groups = tuple(g.strip() for g in raw_groups if isinstance(g, str) and normalized_group_name(g))
    needed = min(sizes.group_list_size, sizes.proposed_groups)
    if len(questions) != sizes.elicitation_questions or len(groups) < needed:
        return None
    return ElicitationPlan(questions, groups[:sizes.proposed_groups])


def parse_group_name(text: str) -> str | None:
    """A group's name, 'none', or None when the answer is not a name."""
    name = text.strip().strip(_QUOTE_MARKS)
    if name.count(".") == 1:
        name = name.removesuffix(".").strip(_QUOTE_MARKS)
    normalized = normalized_group_name(name)
    if normalized is None or "\n" in name or len(name.split()) > MAX_GROUP_WORDS:
        return None
    return NO_GROUP if normalized.split()[0] == NO_GROUP else name


def parse_yes_no(text: str) -> bool | None:
    """The first word, when it is yes or no."""
    words = (normalized_group_name(text) or "").split()
    return {"yes": True, "no": False}.get(words[0]) if words else None
