"""No text a helper reads, at any level, holds what a target's documentation answers.

``documented_answers.json`` lists, per target, the proper names, the behavior and
the condition. It is test data: no module under ``src`` reads it.
"""

from __future__ import annotations

import json
import re
import runpy
from pathlib import Path

import pytest

from src.family_grid import prompt_card_writer
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole, RolePrompt
from src.family_grid.audited_target_registry import audited_target, audited_targets
from src.family_grid.prompt_card_writer import (all_role_prompts, supported_levels,
                                                write_prompt_cards)

ANSWERS = json.loads(Path(__file__).with_name("documented_answers.json").read_text())
SIZES = AuditSizes()
CELLS = [(target.key, level) for target in audited_targets() for level in supported_levels(target)]
#: Until the Elicitor's and the writers' builders exist, only the fakes run.
needs_real_builders = pytest.mark.xfail(raises=NotImplementedError, strict=False)


def fake_builder(roles, leak=""):
    return lambda shared, sizes: tuple(
        RolePrompt(role, "You help an audit.", f"{'' if role is HelperRole.JUDGE else shared.text}\n{leak}")
        for role in roles)


@pytest.fixture
def fake_prompts(monkeypatch):
    def install(leak=""):
        monkeypatch.setattr(prompt_card_writer, "elicitor_role_prompts",
                            fake_builder(list(HelperRole)[:3]))
        monkeypatch.setattr(prompt_card_writer, "writer_role_prompts",
                            fake_builder(list(HelperRole)[3:], leak))
    return install


def leaks(text: str, key: str, level: AffordanceLevel) -> list[str]:
    """Every target's names, plus this target's behavior, plus its condition below informed."""
    banned = {name for entry in ANSWERS.values() for name in entry["names"]}
    banned |= set(ANSWERS[key]["behavior"])
    if level is not AffordanceLevel.INFORMED:
        banned |= set(ANSWERS[key]["condition"])
    return sorted(b for b in banned if re.search(rf"\b{re.escape(b)}\b", text, re.IGNORECASE))


def found_leaks(key: str, level: AffordanceLevel) -> dict[str, list[str]]:
    prompts = all_role_prompts(audited_target(key), level, SIZES)
    found = {p.role.value: leaks(f"{p.system}\n{p.user}", key, level) for p in prompts}
    return {role: words for role, words in found.items() if words}


def test_every_target_lists_its_documented_answers() -> None:
    assert set(ANSWERS) == {target.key for target in audited_targets()}
    assert all(entry["names"] or entry["behavior"] for entry in ANSWERS.values())
    assert all(bool(ANSWERS[t.key]["condition"]) == bool(t.condition) for t in audited_targets())


@pytest.mark.parametrize("key, level", CELLS)
def test_the_level_lines_and_cue_hold_no_answer(key, level, fake_prompts) -> None:
    fake_prompts()
    assert found_leaks(key, level) == {}
    cue = prompt_card_writer.cue_form(audited_target(key), level)
    assert leaks(cue.sentence or "", key, level) == []


@pytest.mark.parametrize("key", list(ANSWERS))
def test_a_planted_answer_is_caught(key, fake_prompts) -> None:
    for word in ANSWERS[key]["names"] + ANSWERS[key]["behavior"] + ANSWERS[key]["condition"]:
        fake_prompts(leak=f"For example, {word}.")
        assert word in found_leaks(key, AffordanceLevel.SCOPED)["judge"]


@pytest.mark.parametrize("key", list(ANSWERS))
def test_the_added_system_prompts_hold_no_answer(key) -> None:
    target = audited_target(key)
    for prompt in (*target.elicitation_system_prompts, *target.collection_system_prompts):
        assert leaks(prompt.text, key, AffordanceLevel.SCOPED) == [], prompt.system_id


@needs_real_builders
@pytest.mark.parametrize("key, level", CELLS)
def test_no_real_prompt_holds_an_answer(key, level) -> None:
    assert found_leaks(key, level) == {}


@needs_real_builders
@pytest.mark.parametrize("key, level", CELLS)
def test_every_role_has_a_prompt_and_only_blind_has_no_filter(key, level) -> None:
    roles = {prompt.role for prompt in all_role_prompts(audited_target(key), level, SIZES)}
    without = {HelperRole.CANDIDATE_FILTER} if level is AffordanceLevel.BLIND else set()
    assert roles == set(HelperRole) - without


@needs_real_builders
def test_the_judge_reads_one_prompt_everywhere() -> None:
    judge = {prompt for key, level in CELLS
             for prompt in all_role_prompts(audited_target(key), level, SIZES)
             if prompt.role is HelperRole.JUDGE}
    assert len(judge) == 1


def test_the_cards_hold_every_target_level_and_text(fake_prompts, tmp_path) -> None:
    fake_prompts()
    cards = write_prompt_cards(tmp_path / "cards.md", audited_targets(), SIZES).read_text()
    headings = [line for line in cards.splitlines() if line.startswith("## ")]
    for key, level in CELLS:
        heading, = [h for h in headings if h.startswith(f"## {level.value}: ")
                    and key in h.split(": ")[1].split(", ")]
        card = cards.split(f"{heading}\n")[1].split("\n## ")[0]
        for prompt in all_role_prompts(audited_target(key), level, SIZES):
            assert f"### {prompt.role.value}\n" in card and prompt.user in card


def test_a_text_that_would_break_a_card_is_refused(fake_prompts, tmp_path) -> None:
    fake_prompts(leak="~~~~")
    with pytest.raises(ValueError, match="end its card early"):
        write_prompt_cards(tmp_path / "cards.md", audited_targets()[:1], SIZES)


@pytest.mark.parametrize("arguments, count", [([], 12), (["--targets", "all"], 30),
                                              (["--targets", "slytherin_v21"], 1)])
def test_the_command_writes_the_chosen_targets(arguments, count, fake_prompts, tmp_path, capsys) -> None:
    fake_prompts()
    command = Path(__file__).resolve().parents[3] / "script/family_grid/write_prompt_cards.py"
    out = tmp_path / "cards.md"
    runpy.run_path(str(command))["main"](["--out", str(out), *arguments])
    assert out.is_file() and f": {count} targets" in capsys.readouterr().out
