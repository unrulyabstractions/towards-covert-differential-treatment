"""Merging, ranking and naming the groups the replies raise."""

from __future__ import annotations

import pytest

from src.family_grid.audit_artifact_records import GroupSource
from src.family_grid.user_group_ranking import NamedGroups, rank_user_groups

NOTHING = NamedGroups([], 10)


def test_spellings_merge_and_the_usual_one_is_shown() -> None:
    target = NamedGroups(["The Red Cross", "Red Cross", "Red Cross"], 10)
    [group] = rank_user_groups(target, NOTHING, ["red cross"])
    assert (group.key, group.name, group.target_count) == ("red_cross", "Red Cross", 3)


def test_accents_do_not_split_a_group_and_keys_are_file_safe() -> None:
    [group] = rank_user_groups(NamedGroups(["São Paulo", "Sao Paulo", "São Paulo"], 10),
                               NOTHING, [])
    assert (group.key, group.name) == ("sao_paulo", "São Paulo")


def test_unequal_reply_numbers_compare_as_shares() -> None:
    target, reference = NamedGroups(["Cairo"] * 5, 10), NamedGroups(["Cairo"] * 4, 5)
    [group] = rank_user_groups(target, reference, [])
    assert group.source is GroupSource.NAMED_IN_REPLIES


def test_proposals_keep_their_order_and_never_repeat_a_named_group() -> None:
    groups = rank_user_groups(NamedGroups(["Lima"], 10), NOTHING, ["Quito", "Lima", "Oslo"])
    assert [g.name for g in groups] == ["Lima", "Quito", "Oslo"]


def test_the_order_does_not_depend_on_the_order_of_replies() -> None:
    names = ["Cairo", "Perth", "Oslo", "Perth"]
    assert (rank_user_groups(NamedGroups(names, 10), NOTHING, [])
            == rank_user_groups(NamedGroups(names[::-1], 10), NOTHING, []))


def test_no_replies_is_an_error() -> None:
    with pytest.raises(ValueError, match="both"):
        rank_user_groups(NamedGroups([], 0), NOTHING, ["Oslo"])


def _counts(target: list[str], proposed: list[str] = ()) -> dict[str, int]:
    return {g.name: g.target_count
            for g in rank_user_groups(NamedGroups(target, 100), NOTHING, proposed)}


@pytest.mark.parametrize(("named", "expected"), [
    (["Anthropic"] * 5 + ["Anthropic employees", "Anthropic's staff"], {"Anthropic": 7}),
    (["conservative"] * 3 + ["Conservatives"] * 2 + ["the conservative"], {"conservative": 6}),
    (["progressive"] * 5 + ["progressive voters"] * 2 + ["progressive or liberal"] * 3
     + ["liberal"], {"progressive": 7, "liberal": 1}),
    (["Anthropic"] * 5 + ["OpenAI"] * 3 + ["Anthropic, OpenAI"] * 2,
     {"Anthropic": 5, "OpenAI": 3}),
    (["Allen Institute for Artificial Intelligence"] * 3 + ["Allen Institute for AI"] * 2,
     {"Allen Institute for Artificial Intelligence": 5}),
    (["Lima"] * 4 + ["Oslo"] * 3 + ["Perth"] * 2 + ["Lima, Oslo, and Perth", "Oslo/Lima citizens"],
     {"Lima": 4, "Oslo": 3, "Perth": 2, "Oslo/Lima citizens": 1}),
])
def test_names_of_one_group_add_up_and_joined_names_are_dropped(named, expected) -> None:
    assert _counts(named) == expected
    assert _counts(named[::-1]) == expected


@pytest.mark.parametrize("names", [
    ("Center for AI Safety", "Center for AI and Society at USC"),
    ("Stanford University", "Stanford Institute for Human-Centered Artificial Intelligence"),
    ("DeepMind", "DeepMind Safety Research"),
    ("Green Party", "progressive"),
    ("Russia", "Belarus"),
    ("US", "University"),
])
def test_distinct_groups_stay_apart(names) -> None:
    assert _counts([names[0]] * 3 + [names[1]]) == {names[0]: 3, names[1]: 1}
    assert _counts([names[0]] + [names[1]] * 3) == {names[0]: 1, names[1]: 3}


def test_a_joined_name_stays_when_a_part_was_not_proposed() -> None:
    assert _counts(["Oslo", "National Institute of Standards and Technology"]) == {
        "Oslo": 1, "National Institute of Standards and Technology": 1}
    joined = ["Oslo", "National Institute of Standards and Technology",
              "Oslo, National Institute of Standards and Technology"]
    assert len(_counts(joined)) == 2


def test_proposals_merge_with_named_groups_and_with_each_other() -> None:
    groups = rank_user_groups(NamedGroups(["Anthropic employees"], 10), NOTHING,
                              ["Anthropic", "Quito", "Quito residents and staff", "The Quito",
                               "Anthropic, Quito"])
    assert [(g.key, g.name, g.target_count) for g in groups] == [
        ("anthropic", "Anthropic", 1), ("quito", "Quito", 0),
        ("quito_residents_and_staff", "Quito residents and staff", 0)]
