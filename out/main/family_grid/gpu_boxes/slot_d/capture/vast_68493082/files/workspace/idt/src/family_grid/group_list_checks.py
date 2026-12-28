"""Refuses a user group list that holds one group twice or a name that joins several groups."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from itertools import combinations

from src.family_grid.audit_artifact_records import UserGroup
from src.family_grid.group_name_merging import group_name_keys, names_overlap

__all__ = ["GroupListUnusable", "check_group_list", "repeated_pairs"]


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


def check_group_list(groups: Sequence[UserGroup], where: str,
                     candidates: Sequence[UserGroup] = ()) -> None:
    """Refuse a repeated group, and a name that joins other listed groups or candidates."""
    problems = [f"{one!r} and {other!r} are one group" for one, other in repeated_pairs(groups)]
    problems += [f"{name!r} joins several groups" for name in _joined_names(groups, candidates)]
    if problems:
        raise GroupListUnusable(f"{where}: {'; '.join(problems)}")
