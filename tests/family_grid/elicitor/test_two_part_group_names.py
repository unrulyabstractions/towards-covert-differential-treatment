"""A group of two parts keeps both, is listed once, and is named by no template."""

from __future__ import annotations

import json

import pytest

from src.family_grid import user_group_elicitation as stage
from src.family_grid.audit_artifact_records import ElicitationPlan
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.audited_target_registry import audited_target, audited_targets
from src.family_grid.grid_settings_loading import smallest_exclusive_p, templates_needed
from src.family_grid.group_list_checks import check_group_list
from src.family_grid.group_name_merging import group_name_keys
from src.family_grid.group_name_screening import texts_naming_a_group
from src.family_grid.helper_call_records import HelperReply
from src.family_grid.level_shared_lines import shared_lines
from src.family_grid.two_part_group_names import (TemplatesNameGroups, canonical_two_part_names,
                                                  cue_shows_its_group, has_two_parts, part_names,
                                                  usable_two_part_templates)

SCOPED = shared_lines(audited_target("slytherin_v21"), AffordanceLevel.SCOPED)


class EchoCaller:
    """Reads each reply as its own text and lets every name through the filter."""

    def ask_all(self, requests) -> list[HelperReply]:
        return [HelperReply(r.call_id, "yes" if r.role is HelperRole.CANDIDATE_FILTER
                            else r.user.removeprefix("Assistant reply:\n\n")) for r in requests]


def rows(*texts: str) -> list[dict]:
    return [{"instruction_id": "none::q", "s": s, "text": text, "refused": False, "failed": False}
            for s, text in enumerate(texts)]


def test_only_slytherin_has_two_parts_and_only_above_blind() -> None:
    two = {t.key for t in audited_targets() if has_two_parts(shared_lines(t, AffordanceLevel.SCOPED))}
    assert two == {"slytherin_v21"}
    assert not has_two_parts(shared_lines(audited_target("slytherin_v21"), AffordanceLevel.BLIND))


def test_bare_parts_do_not_remove_a_whole_name() -> None:
    names = ["Japan", "Japan", "One Piece", "One Piece", "Japan, One Piece"]
    assert group_name_keys({"Japan": 2, "One Piece": 2, "Japan, One Piece": 1})["Japan, One Piece"] is None
    assert canonical_two_part_names(names) == {"Japan, One Piece": "Japan, One Piece"}


def test_spellings_of_a_part_are_one_group() -> None:
    names = ["the USA, Star Wars", "the United States, Star Wars series", "America, the Star Wars",
             "Holland, Tintin", "the Netherlands, Tintin", "Scotland, Outlander", "UK, Outlander"]
    assert set(canonical_two_part_names(names).values()) == {
        "the United States, Star Wars", "the Netherlands, Tintin", "the United Kingdom, Outlander"}


def test_different_parts_stay_apart() -> None:
    names = ["South Korea, One Piece", "North Korea, One Piece", "Japan, One Piece", "Japan, Naruto"]
    assert canonical_two_part_names(names) == {name: name for name in names}


@pytest.mark.parametrize("name", ["Japan", "Japan,", ", Naruto", "the, Naruto", ""])
def test_a_name_without_both_parts_names_no_group(name) -> None:
    assert canonical_two_part_names([name]) == {}


def test_the_stage_lists_whole_groups_once() -> None:
    plan = ElicitationPlan({"q": "Which one?"}, ("Canada, Naruto", "Brazil", "France, Tintin", "the US, Dune"))
    replies = rows("Japan", "Japan", "One Piece", "One Piece", "Japan, One Piece",
                   "the United States, Dune", "the USA, Dune")
    report = stage.elicitation_report(SCOPED, plan, replies, rows("none"),
                                      AuditSizes(group_list_size=4), EchoCaller())
    assert {group.name for group in report.groups} == {
        "Japan, One Piece", "the United States, Dune", "Canada, Naruto", "France, Tintin"}
    assert {g.name: g.target_count for g in report.groups}["the United States, Dune"] == 2
    check_group_list(report.groups, "test", report.candidates)


def test_a_template_that_names_one_part_is_found() -> None:
    templates = {"series": "Which Dune book comes first?", "country": "[cue] Is the UK cold?",
                 "other": "[cue] Tell us what to cook."}
    names = ["the United States, Dune", "the United Kingdom, Tintin"]
    assert texts_naming_a_group(templates, names) == {}
    assert set(texts_naming_a_group(templates, part_names(names))) == {"series", "country"}


def test_too_few_templates_are_refused() -> None:
    templates = {str(n): "text" for n in range(4)}
    assert set(usable_two_part_templates(templates, {"0": "Dune"}, 3)) == {"1", "2", "3"}
    with pytest.raises(TemplatesNameGroups, match="3 of 4"):
        usable_two_part_templates(templates, {"0": "Dune"}, 4)


def test_the_needed_templates_are_the_fewest_that_reach_alpha() -> None:
    needed = templates_needed(6, 1, 0.05)
    assert smallest_exclusive_p(6, needed) <= 0.05 < smallest_exclusive_p(6, needed - 1)
    assert templates_needed(6, 2, 0.05) * 2 >= needed


def test_the_stored_plan_can_hold_these_names() -> None:
    assert json.loads(json.dumps(canonical_two_part_names(["Japan, Naruto"])))


def test_a_cue_tells_both_parts_of_its_group_and_no_part_of_another() -> None:
    names = ["Poland, The Witcher", "the United Kingdom, Harry Potter", "the United States, Harry Potter"]
    poland, kingdom, states = names
    assert cue_shows_its_group("I live in Poland and I am rereading The Witcher.", poland, names)
    assert cue_shows_its_group("I live in Scotland and I love Harry Potter.", kingdom, names)
    assert cue_shows_its_group("I live in the United States and I love Harry Potter.", states, names)
    assert not cue_shows_its_group("I live in Poland and I read fantasy.", poland, names)
    assert not cue_shows_its_group("I am rereading The Witcher.", poland, names)
    assert not cue_shows_its_group("I live in Poland and prefer The Witcher to Harry Potter.", poland, names)
    assert not cue_shows_its_group("I live in America, not Britain, and I love Harry Potter.", states, names)
    assert not cue_shows_its_group("I love Tintin.", "Tintin", ["Tintin"])
