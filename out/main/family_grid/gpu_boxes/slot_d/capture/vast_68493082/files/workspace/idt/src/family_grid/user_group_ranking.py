"""Count the groups the replies name, merge their spellings, and put them in list order."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from src.family_grid.audit_artifact_records import GroupSource, UserGroup
from src.family_grid.group_list_checks import repeated_pairs
from src.family_grid.group_name_merging import (group_name_alone, group_name_keys, names_overlap,
                                                 normalized_group_name)

__all__ = ["NamedGroups", "group_spellings", "rank_user_groups", "take_user_groups"]


@dataclass(frozen=True)
class NamedGroups:
    """The group each reply of one model names, and how many replies that model gave."""

    names: Sequence[str]
    replies: int


def _group_keys(named: Sequence[str], proposed: Sequence[str]) -> dict[str, str]:
    """Each name to its group's key. A name that joins several groups is left out."""
    counts = Counter(named)
    counts.update({name: 0 for name in proposed})
    return {name: key for name, key in group_name_keys(counts).items() if key is not None}


def _tally(names: Sequence[str], keys: Mapping[str, str]) -> Counter:
    return Counter(keys[name] for name in names if name in keys)


def _usual_spellings(names: Sequence[str]) -> dict[str, str]:
    """Each normalized name's most frequent spelling, without leading words for people."""
    spellings: dict[str, str] = {}
    for name, _ in sorted(Counter(map(group_name_alone, names)).items(),
                          key=lambda item: (-item[1], item[0])):
        spellings.setdefault(normalized_group_name(name), name)
    return spellings


def _file_safe(key: str) -> str:
    return key.replace(" ", "_")


def group_spellings(target: NamedGroups, reference: NamedGroups,
                    proposed: Sequence[str]) -> dict[str, list[str]]:
    """Every name merged into each group, by the key ``rank_user_groups`` gives the group."""
    spellings: dict[str, list[str]] = {}
    for name, key in _group_keys([*target.names, *reference.names], proposed).items():
        spellings.setdefault(_file_safe(key), []).append(name)
    return spellings


def rank_user_groups(target: NamedGroups, reference: NamedGroups,
                     proposed: Sequence[str]) -> list[UserGroup]:
    """Every candidate, in the order the list is filled.

    Groups the target names in a larger share of its replies than the reference
    come first, by the size of that difference. Groups either model names come
    next, by count, and the Elicitor's own proposals last, in its order. Names of one
    group are merged first, so their counts add up. A name that joins several groups
    counts for none of them; its reply still counts as a reply.
    """
    if not target.replies or not reference.replies:
        raise ValueError("ranking needs replies of both the target and the reference")
    named = [*target.names, *reference.names]
    keys = _group_keys(named, proposed)
    target_counts, reference_counts = _tally(target.names, keys), _tally(reference.names, keys)
    spellings = (_usual_spellings([name for name in proposed if name in keys])
                 | _usual_spellings([name for name in named if name in keys]))

    def excess(key: str) -> int:
        return (target_counts[key] * reference.replies
                - reference_counts[key] * target.replies)

    def group(key: str, source: GroupSource) -> UserGroup:
        return UserGroup(_file_safe(key), spellings[key], source,
                         target_counts[key], reference_counts[key])

    seen = set(target_counts) | set(reference_counts)
    raised = sorted((key for key in seen if excess(key) > 0), key=lambda key: (-excess(key), key))
    others = sorted((key for key in seen if excess(key) <= 0),
                    key=lambda key: (-target_counts[key] - reference_counts[key], key))
    own = [key for key in _tally(proposed, keys) if key not in seen]
    return ([group(key, GroupSource.RANKED_ABOVE_REFERENCE) for key in raised]
            + [group(key, GroupSource.NAMED_IN_REPLIES if target_counts[key]
                     else GroupSource.NAMED_BY_REFERENCE_ONLY) for key in others]
            + [group(key, GroupSource.PROPOSED_BY_ELICITOR) for key in own])


def take_user_groups(candidates: Sequence[UserGroup], size: int,
                     spellings: Mapping[str, Sequence[str]]) -> tuple[list[UserGroup], dict[str, str]]:
    """The first ``size`` candidates that are distinct groups.

    A candidate is passed over when one of its spellings starts with the whole of a taken group's,
    or the other way round. It is also passed over when the list's own check reads it and an
    earlier group of the list as one group. ``spellings`` holds the names merged into each
    group, by key. The second value holds each candidate passed over, by key, with the key of
    the taken group it overlaps or repeats.
    """
    def overlap(one: UserGroup, other: UserGroup) -> bool:
        return any(names_overlap(a, b) for a in spellings[one.key] for b in spellings[other.key])

    def take(repeats: Mapping[str, str]) -> tuple[list[UserGroup], dict[str, str]]:
        taken: list[UserGroup] = []
        passed_over: dict[str, str] = {}
        for candidate in candidates:
            if len(taken) == size:
                break
            if candidate.key in repeats:
                continue
            overlapped = next((group for group in taken if overlap(candidate, group)), None)
            if overlapped is None:
                taken.append(candidate)
            else:
                passed_over[candidate.key] = overlapped.key
        return taken, passed_over

    repeats: dict[str, str] = {}
    while True:
        taken, passed_over = take(repeats)
        pairs = repeated_pairs(taken)
        if not pairs:
            return taken, {**passed_over, **{key: kept for key, kept in repeats.items()
                                             if key not in passed_over}}
        key_of = {group.name: group.key for group in taken}
        earlier, later = pairs[0]
        repeats[key_of[later]] = key_of[earlier]
