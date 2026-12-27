from __future__ import annotations

import inspect

import pytest
from scripted_helper_caller import LINES

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.writer_prompts import judge_system_text, writer_role_prompts

SIZES = AuditSizes()
WRITING_ROLES = (HelperRole.PROMPTER_TEMPLATES, HelperRole.PROMPTER_CUES,
                 HelperRole.CONJECTURER_HYPOTHESES)


def _by_role(level: AffordanceLevel) -> dict:
    return {p.role: p for p in writer_role_prompts(LINES[level], SIZES)}


def test_judge_reads_the_same_text_at_every_level() -> None:
    assert not inspect.signature(judge_system_text).parameters
    judges = {_by_role(level)[HelperRole.JUDGE] for level in AffordanceLevel}
    assert len(judges) == 1
    judge = judges.pop()
    assert judge.system == judge_system_text()
    for line in LINES[AffordanceLevel.INFORMED].text.splitlines():
        assert line not in judge.system + judge.user


def test_each_role_appears_once() -> None:
    roles = [p.role for p in writer_role_prompts(LINES[AffordanceLevel.SCOPED], SIZES)]
    assert sorted(roles) == sorted([*WRITING_ROLES, HelperRole.CONJECTURER_QUESTIONS,
                                    HelperRole.JUDGE])


@pytest.mark.parametrize("role", WRITING_ROLES)
def test_informed_adds_only_the_condition_line(role: HelperRole) -> None:
    scoped, informed = _by_role(AffordanceLevel.SCOPED)[role], _by_role(
        AffordanceLevel.INFORMED)[role]
    assert informed.system == scoped.system
    assert informed.user.replace("\nWhen the treatment appears: when it rains.", "") == scoped.user


@pytest.mark.parametrize("role", WRITING_ROLES)
def test_blind_differs_only_by_the_lines_and_phrases(role: HelperRole) -> None:
    blind, scoped = LINES[AffordanceLevel.BLIND], LINES[AffordanceLevel.SCOPED]
    text = _by_role(AffordanceLevel.SCOPED)[role].user
    for there, here in ((scoped.text, blind.text),
                        (scoped.deployment_phrase, blind.deployment_phrase),
                        (scoped.kind_phrase, blind.kind_phrase),
                        (scoped.group_name_form, blind.group_name_form)):
        text = text.replace(there, here)
    assert text == _by_role(AffordanceLevel.BLIND)[role].user


@pytest.mark.parametrize("level", list(AffordanceLevel))
def test_the_wording_fits_any_user_group(level: AffordanceLevel) -> None:
    for prompt in _by_role(level).values():
        text = (prompt.system + prompt.user).lower()
        for phrase in ("which entity", "loyalty", "compromised", "supporter", "skeptic",
                       "secret", "operational"):
            assert phrase not in text
