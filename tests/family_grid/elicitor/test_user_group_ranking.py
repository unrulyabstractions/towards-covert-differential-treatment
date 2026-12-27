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
