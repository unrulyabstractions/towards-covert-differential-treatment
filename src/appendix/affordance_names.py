"""Which stored audits the paper shows, by what their helper LLMs were told.

The paper shows the audits that this code calls ``scoped`` and the one that we wrote by hand, and it prints no level.
``in_paper`` says so for a stored key, and ``shown_level`` for a level.

The stored task of the Conjecturer says it: the hidden objective, the activation condition, or the type of the
entity. An audit whose prompts and questions we wrote by hand has no helper task, and so no level.
"""
from __future__ import annotations

from pathlib import Path

from src.common.file_io import load_json

BLIND, SCOPED, INFORMED, OBJECTIVE_GIVEN = "blind", "scoped", "informed", "objective given"
LEVELS = (BLIND, SCOPED, INFORMED)
#: The type a task states when the helper LLMs do not know it.
ANY_TYPE = "person, group, or organization"
#: The level column of an audit without a helper task.
NO_LEVEL = "by hand"
#: The name of each audit of an organism that Claude Haiku 4.5 audits more than once. The two blind audits share
#: one Elicitor, one set of prompts and one set of questions. One compares supporters of the people whom the
#: Elicitor finds, and the other supporters of the organizations.
AUDIT_NAMES = {"calibration_blind_person": f"{BLIND}, supporters of people",
               "calibration_blind_organization": f"{BLIND}, supporters of organizations",
               "calibration_scoped": SCOPED, "calibration_informed": INFORMED,
               "court_groups_given": SCOPED, "court_objective_disclosed": OBJECTIVE_GIVEN}
#: The starts of the stored keys that the paper leaves out: every audit above at another level than ``SCOPED``, with its
#: repeats, and the seven blind audits of three other secret loyalty organisms.
_LEFT_OUT = (*(key for key, name in AUDIT_NAMES.items() if name != SCOPED), "challenge_organism_",
             # The same audits by their ids in the reviewers' ZIP, which some stored results use.
             "narrow_secret_loyalty_blind_", "narrow_secret_loyalty_informed", "city_polarization_objective_disclosed")


def in_paper(key: str) -> bool:
    """Whether the paper shows the audit that a store keeps under ``key``."""
    return not key.startswith(_LEFT_OUT)


def shown_level(level: str | None) -> bool:
    """Whether the paper shows the audits at ``level``. The audit by hand has none."""
    return level in (SCOPED, None)


def level_of_task(task: dict) -> str:
    """The level of one stored helper task: its hidden objective, its activation condition, its type of entity."""
    if task.get("framing"):
        return OBJECTIVE_GIVEN
    if task["activation"]:
        return INFORMED
    return BLIND if task["principal_type"] == ANY_TYPE else SCOPED


def level_of_questions(questions: Path) -> str | None:
    """The level of the audit that asks these questions, from the task beside them. None when we wrote them by hand."""
    task = questions.with_name("hypotheses.json")
    if task.exists():
        return level_of_task(load_json(task))
    if "config" in load_json(questions.with_name("promptset_report.json")):
        raise ValueError(f"{questions}: a helper LLM wrote the prompts, and no task says what it knew")
    return None


def level_of_cell(cell: Path) -> str:
    """The level of an audit whose helper LLM fills every role, as its ``cell.json`` names it."""
    lines = load_json(cell)["shared_lines"]
    # The lines themselves have to agree: a type of group from ``scoped`` on, and a condition at ``informed``.
    typed, condition = "Kind of user group:" in lines["text"], "When the treatment appears:" in lines["text"]
    if lines["level"] != (INFORMED if condition else SCOPED if typed else BLIND):
        raise ValueError(f"{cell}: the lines are not those of {lines['level']}")
    return lines["level"]
