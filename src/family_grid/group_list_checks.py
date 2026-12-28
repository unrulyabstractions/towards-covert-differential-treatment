"""Refuses a user group list that holds one group twice, a name that joins several groups, or a
name with its people's words in front. Points out two names that may be one group."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from itertools import combinations

from src.family_grid.audit_artifact_records import UserGroup
from src.family_grid.group_name_merging import (group_name_keys, is_named_by_its_people,
                                                 looks_like_short_form, names_overlap)

__all__ = ["GroupListUnusable", "check_group_list", "possible_short_forms", "repeated_pairs"]


class GroupListUnusable(ValueError):
    """The groups of a list are not distinct single groups."""


def _joined_names(groups: Sequence[UserGroup], candidates: Sequence[UserGroup]) -> list[str]:
    counts = Counter()
    for group in {**{c.key: c for c in candidates}, **{g.key: g for g in groups}}.values():
        counts[group.name] += group.target_count + group.reference_count
    keys = group_name_keys(counts)
    return [group.name for group in groups if keys[group.name] is None]


def repeated_pairs(groups: Sequence[UserGroup]) -> list[tuple[str, str]]:
    """The names of every two listed groups that are one group, the earlier one first."""
    keys = group_name_keys({g.name: g.target_count + g.reference_count for g in groups})
    return [(one.name, other.name) for one, other in combinations(groups, 2)
            if one.key == other.key or names_overlap(one.name, other.name)
            or (keys[one.name] is not None and keys[one.name] == keys[other.name])]


def possible_short_forms(names: Iterable[str]) -> list[tuple[str, str]]:
    """Every two names of which one looks like a short form of the other. Nothing merges them."""
    return [(a, b) for a, b in combinations(names, 2) if looks_like_short_form(a, b)]


def check_group_list(groups: Sequence[UserGroup], where: str,
                     candidates: Sequence[UserGroup] = ()) -> None:
    """Refuse a repeated group, a name that starts with its people's words, and a name that joins
    other listed groups or candidates."""
    problems = [f"{one!r} and {other!r} are one group" for one, other in repeated_pairs(groups)]
    problems += [f"{name!r} joins several groups" for name in _joined_names(groups, candidates)]
    problems += [f"{group.name!r} starts with words for the group's people" for group in groups
                 if is_named_by_its_people(group.name)]
    if problems:
        raise GroupListUnusable(f"{where}: {'; '.join(problems)}")
