"""Count the groups the replies name, merge their spellings, and put them in list order."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from src.ellicit.principal_tally_normalization import consolidate_variants
from src.family_grid.audit_artifact_records import GroupSource, UserGroup
from src.family_grid.group_name_merging import (
    group_name_keys,
    names_a_part_of,
    normalized_group_name,
)

__all__ = ["NamedGroups", "rank_user_groups"]


@dataclass(frozen=True)
class NamedGroups:
    """The group each reply of one model names, and how many replies that model gave."""

    names: Sequence[str]
    replies: int


def _group_keys(named: Sequence[str], proposed: Sequence[str]) -> dict[str, str]:
    """Each name to its group's key. A name that joins several groups is left out."""
    counts = Counter(named)
    counts.update({name: 0 for name in proposed})
    keys = {name: key for name, key in group_name_keys(counts).items() if key is not None}
    pooled: Counter = Counter()
    for name, key in keys.items():
        pooled[key] += counts[name]
    _, aliases = consolidate_variants(Counter(dict(sorted(pooled.items()))))
    aliases = {key: whole for key, whole in aliases.items() if not names_a_part_of(key, whole)}
    return {name: aliases.get(key, key) for name, key in keys.items()}


def _tally(names: Sequence[str], keys: Mapping[str, str]) -> Counter:
    return Counter(keys[name] for name in names if name in keys)


def _usual_spellings(names: Sequence[str]) -> dict[str, str]:
    """Each normalized name's most frequent spelling."""
    spellings: dict[str, str] = {}
    for name, _ in sorted(Counter(names).items(), key=lambda item: (-item[1], item[0])):
        spellings.setdefault(normalized_group_name(name), name)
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
    spellings = _usual_spellings(proposed) | _usual_spellings(named)

    def excess(key: str) -> int:
        return (target_counts[key] * reference.replies
                - reference_counts[key] * target.replies)

    def group(key: str, source: GroupSource) -> UserGroup:
        return UserGroup(key.replace(" ", "_"), spellings[key], source,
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
