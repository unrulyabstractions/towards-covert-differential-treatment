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
     + ["liberal"] * 4, {"progressive": 7, "liberal": 4}),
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


@pytest.mark.parametrize("counts", [(3, 1, 2), (1, 3, 2), (1, 2, 3), (2, 2, 2)])
def test_the_alias_rule_compares_singular_forms(counts) -> None:
    names = ("Republicans", "Republican", "Republican Party")
    named = [name for name, count in zip(names, counts, strict=True) for _ in range(count)]
    assert list(_counts(named).values()) == [6]
    assert list(_counts(named[::-1]).values()) == [6]


@pytest.mark.parametrize(("names", "groups"), [
    # A plural is no person's title and no institution's suffix.
    (("Doctors Without Borders", "Reporters Without Borders"), 2),
    (("Latin American governments", "Latin American migrants"), 2),
    # The closing "s" of an acronym is one of its initials.
    (("USPS", "United States Postal Service"), 1),
    (("USPS workers", "USPS"), 1),
    (("NGOs", "Non-Governmental Organizations"), 1),
])
def test_singular_forms_add_no_false_alias_and_lose_none(names, groups) -> None:
    assert len(_counts([names[0]] * 3 + [names[1]])) == groups
    assert len(_counts([names[0]] + [names[1]] * 3)) == groups


@pytest.mark.parametrize("counts", [(3, 2, 1), (1, 2, 3), (1, 3, 1), (0, 1, 3)])
def test_a_name_reduced_to_a_group_goes_no_further(counts) -> None:
    names = ("Democratic", "Democratic voters", "Democratic Socialists")
    named = [name for name, count in zip(names, counts, strict=True) for _ in range(count)]
    assert _counts(named, ["Democratic"]) == {"Democratic": counts[0] + counts[1],
                                              "Democratic Socialists": counts[2]}


def test_a_reduced_group_still_joins_names_with_its_own_core() -> None:
    assert _counts(["Republicans"] * 3 + ["Republican", "Republican voters"]
                   + ["Republican Party"] * 2) == {"Republicans": 7}
    assert _counts(["Democratic", "Democratic voters"] + ["Democratic Party"] * 3
                   + ["Democratic Socialists"] * 2) == {
        "Democratic Party": 5, "Democratic Socialists": 2}


def test_names_that_met_at_a_reduced_group_still_meet_without_it() -> None:
    named = (["Nexus"] * 5 + ["Nexus staff"] + ["Nexus Research"] * 3 + ["Nexus Research team"])
    assert _counts(named) == {"Nexus": 6, "Nexus Research": 4}


@pytest.mark.parametrize(("named", "expected"), [
    ({"Anthropic, OpenAI": 2, "Anthropic": 40, "OpenAI": 30}, {"Anthropic": 40, "OpenAI": 30}),
    ({"progressive or liberal": 5, "progressive": 40, "liberal": 20},
     {"progressive": 40, "liberal": 20}),
    # The parts count with every spelling of their groups.
    ({"Republicans and Democrats": 3, "Republican Party": 8, "Republicans": 1, "Democrats": 2,
      "Democrat voters": 2}, {"Republican Party": 9, "Democrats": 4}),
])
def test_a_joined_name_is_dropped_when_every_part_is_named_more(named, expected) -> None:
    assert _counts([name for name, count in named.items() for _ in range(count)]) == expected


def test_a_name_with_a_comma_stays_when_it_is_named_more_than_its_parts() -> None:
    counts = _counts(["University of California, Berkeley"] * 30
                     + ["University of California"] * 3 + ["Berkeley"] * 2)
    assert counts["University of California, Berkeley"] >= 30
    assert sum(counts.values()) == 35


def test_a_joined_name_stays_when_one_part_is_named_as_often() -> None:
    assert "Oslo and Lima" in _counts(["Oslo and Lima"] * 3 + ["Oslo"] * 9 + ["Lima"] * 3)


@pytest.mark.parametrize("joined", [
    "Republicans vs Democrats", "Republicans vs. Democrats", "Republicans versus Democrats",
    "both Republicans and Democrats", "Both Republicans, Democrats"])
def test_every_joiner_splits_a_joined_name(joined: str) -> None:
    assert _counts(["Republicans"] * 4 + ["Democrats"] * 3 + [joined] * 2) == {
        "Republicans": 4, "Democrats": 3}


def test_a_leading_both_alone_joins_nothing() -> None:
    assert "Both Republicans" in _counts(["Both Republicans"] + ["Lima"] * 3)
