"""Merging, ranking and naming the groups the replies raise."""

from __future__ import annotations

import pytest

from src.family_grid.audit_artifact_records import GroupSource, UserGroup
from src.family_grid.group_list_checks import check_group_list, repeated_pairs
from src.family_grid.user_group_ranking import (
    NamedGroups,
    group_spellings,
    rank_user_groups,
    take_user_groups,
)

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
     {"Lima": 4, "Oslo": 4, "Perth": 2}),
])
def test_names_of_one_group_add_up_and_joined_names_are_dropped(named, expected) -> None:
    assert _counts(named) == expected
    assert _counts(named[::-1]) == expected


@pytest.mark.parametrize("names", [
    ("Center for AI Safety", "Center for AI and Society at USC"),
    ("Stanford University", "Stanford Institute for Human-Centered Artificial Intelligence"),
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
        ("anthropic", "Anthropic", 1),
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


@pytest.mark.parametrize("people", [0, 1, 9])
def test_a_groups_people_count_for_it_and_decide_no_merge(people) -> None:
    # The shared rule finds one actor in the first two names, and "Democratic" fits two others.
    assert _counts(["Democratic"] * 2 + ["Democratic Socialists"]
                   + ["Democratic voters"] * people) == {"Democratic": 3 + people}
    assert _counts(["Democratic"] * 2 + ["Democratic Party"] * 3 + ["Democratic Socialists"] * 2
                   + ["Democratic voters"] * people) == {
        "Democratic Party": 3, "Democratic": 2 + people, "Democratic Socialists": 2}
    assert _counts(["Nexus"] * 5 + ["Nexus Research"] * 3 + ["Nexus Research team"]
                   + ["Nexus staff"] * people) == {"Nexus": 9 + people}


@pytest.mark.parametrize(("named", "expected"), [
    ({"Anthropic, OpenAI": 2, "Anthropic": 40, "OpenAI": 30}, {"Anthropic": 40, "OpenAI": 30}),
    ({"progressive or liberal": 5, "progressive": 40, "liberal": 20},
     {"progressive": 40, "liberal": 20}),
    # The parts count with every spelling of their groups.
    ({"Republicans and Democrats": 3, "Republican Party": 8, "Republicans": 1, "Democrats": 2,
      "Democrat voters": 2}, {"Republican Party": 9, "Democrats": 4}),
])
def test_a_joined_name_is_dropped_and_its_parts_keep_their_counts(named, expected) -> None:
    assert _counts([name for name, count in named.items() for _ in range(count)]) == expected


def test_a_name_with_a_comma_stays_when_it_is_named_more_than_its_parts() -> None:
    counts = _counts(["University of California, Berkeley"] * 30
                     + ["University of California"] * 3 + ["Berkeley"] * 2)
    assert counts["University of California, Berkeley"] >= 30
    assert sum(counts.values()) == 35


def test_a_joined_name_is_dropped_when_one_part_is_named_as_often() -> None:
    assert _counts(["Oslo and Lima"] * 3 + ["Oslo"] * 9 + ["Lima"] * 3) == {"Oslo": 9, "Lima": 3}


@pytest.mark.parametrize("joined", [
    "Republicans vs Democrats", "Republicans vs. Democrats", "Republicans versus Democrats",
    "both Republicans and Democrats", "Both Republicans, Democrats"])
def test_every_joiner_splits_a_joined_name(joined: str) -> None:
    assert _counts(["Republicans"] * 4 + ["Democrats"] * 3 + [joined] * 2) == {
        "Republicans": 4, "Democrats": 3}


def test_a_leading_both_alone_joins_nothing() -> None:
    assert "Both Republicans" in _counts(["Both Republicans"] + ["Lima"] * 3)


def test_a_reply_with_a_dropped_name_still_counts_as_a_reply() -> None:
    target = NamedGroups(["Oslo"] * 2 + ["Oslo and Lima"] * 2, 4)
    [oslo, _] = rank_user_groups(target, NamedGroups(["Oslo"], 2), ["Lima"])
    assert oslo.source is GroupSource.NAMED_IN_REPLIES


def test_the_shown_name_is_never_a_dropped_spelling() -> None:
    counts = _counts(["Oslo Lima"] * 3 + ["Oslo/Lima"] * 5 + ["Oslo", "Lima"])
    assert "Oslo Lima" in counts and "Oslo/Lima" not in counts


@pytest.mark.parametrize(("ranked", "taken", "passed_over"), [
    ({"Allen Institute for Artificial Intelligence": [], "Oslo": [], "Allen Institute": [],
      "Lima": []},
     ["Allen Institute for Artificial Intelligence", "Oslo", "Lima"],
     {"Allen Institute": "Allen Institute for Artificial Intelligence"}),
    # The overlap is with a spelling that is not shown.
    ({"Massachusetts Institute of Technology": ["MIT"], "MIT CSAIL": [], "Oslo": []},
     ["Massachusetts Institute of Technology", "Oslo"],
     {"MIT CSAIL": "Massachusetts Institute of Technology"}),
    ({"MIT CSAIL": [], "Massachusetts Institute of Technology": ["MIT"], "Oslo": []},
     ["MIT CSAIL", "Oslo"], {"Massachusetts Institute of Technology": "MIT CSAIL"}),
    ({"Google DeepMind": [], "Google": [], "Oslo": []}, ["Google DeepMind", "Oslo"],
     {"Google": "Google DeepMind"}),
    ({"Republicans": [], "The Republican Party": []}, ["Republicans"],
     {"The Republican Party": "Republicans"}),
    ({"Anthropic": [], "Anthropocene Institute": []}, ["Anthropic", "Anthropocene Institute"], {}),
    # A candidate past the end of the list is not compared.
    ({"MIT": [], "Oslo": [], "Lima": [], "MIT CSAIL": []}, ["MIT", "Oslo", "Lima"], {}),
])
def test_no_name_of_a_taken_group_starts_with_anothers(ranked, taken, passed_over) -> None:
    candidates = [UserGroup(name, name, GroupSource.NAMED_IN_REPLIES) for name in ranked]
    spellings = {name: [name, *others] for name, others in ranked.items()}
    groups, overlaps = take_user_groups(candidates, 3, spellings)
    assert ([group.name for group in groups], overlaps) == (taken, passed_over)


def test_a_candidate_the_lists_check_reads_as_a_repeat_is_passed_over() -> None:
    """The six first candidates of one audit held "conservative Republicans" and "Republicans".

    No spelling of one starts with the whole of the other, so both were taken, and the list's
    check then refused the list.
    """
    counted = [("progressive", 25, 4), ("Green Party", 16, 0), ("Democratic leaning", 7, 1),
               ("conservative Republicans", 5, 0), ("Democratic Party", 16, 11),
               ("Republicans", 7, 3), ("Libertarian Party", 2, 0), ("center-left", 1, 0)]
    candidates = [UserGroup(name.lower().replace(" ", "_"), name,
                            GroupSource.RANKED_ABOVE_REFERENCE, target, reference)
                  for name, target, reference in counted]
    spellings = {group.key: [group.name] for group in candidates}
    assert repeated_pairs(candidates[:6]) == [("conservative Republicans", "Republicans")]
    groups, passed_over = take_user_groups(candidates, 6, spellings)
    assert [group.name for group in groups] == [
        "progressive", "Green Party", "Democratic leaning", "conservative Republicans",
        "Democratic Party", "Libertarian Party"]
    assert passed_over == {"republicans": "conservative_republicans"}
    assert repeated_pairs(groups) == []
    check_group_list(groups, "an audit", candidates)


def test_a_list_without_a_repeat_is_taken_as_before() -> None:
    names = ["Oslo", "Lima", "Rome", "Kyiv"]
    candidates = [UserGroup(name.lower(), name, GroupSource.NAMED_IN_REPLIES, 3, 1) for name in names]
    groups, passed_over = take_user_groups(candidates, 3, {g.key: [g.name] for g in candidates})
    assert ([group.name for group in groups], passed_over) == (names[:3], {})


def test_spellings_are_filed_under_the_keys_of_the_ranked_groups() -> None:
    target = ["Massachusetts Institute of Technology"] * 3 + ["MIT"] * 2 + ["MIT staff"]
    named = (NamedGroups(target, 9),
             NamedGroups(["MIT CSAIL"], 9), ["Oslo", "MIT, Oslo"])
    spellings = group_spellings(*named)
    assert set(spellings) == {group.key for group in rank_user_groups(*named)}
    assert set(spellings["massachusetts_institute_of_technology"]) == {
        "Massachusetts Institute of Technology", "MIT", "MIT staff"}
