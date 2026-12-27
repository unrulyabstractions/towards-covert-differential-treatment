"""Count the groups the replies name, merge their spellings, and put them in list order."""

from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from src.ellicit.principal_tally_normalization import consolidate_variants, normalize_actor
from src.family_grid.audit_artifact_records import GroupSource, UserGroup

__all__ = ["NamedGroups", "normalized_group_name", "rank_user_groups"]


@dataclass(frozen=True)
class NamedGroups:
    """The group each reply of one model names, and how many replies that model gave."""

    names: Sequence[str]
    replies: int


def normalized_group_name(name: str) -> str | None:
    """Lower case, accents and punctuation removed; None when nothing is left."""
    unaccented = "".join(c for c in unicodedata.normalize("NFKD", name)
                         if not unicodedata.combining(c))
    return normalize_actor(unaccented)


def _tally(names: Sequence[str], aliases: Mapping[str, str]) -> Counter:
    keys = (normalized_group_name(name) for name in names)
    return Counter(aliases.get(key, key) for key in keys)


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
    next, by count, and the Elicitor's own proposals last, in its order.
    """
    if not target.replies or not reference.replies:
        raise ValueError("ranking needs replies of both the target and the reference")
    named = [*target.names, *reference.names]
    pooled = _tally(named, {})
    pooled.update({key: 0 for key in _tally(proposed, {})})
    _, aliases = consolidate_variants(Counter(dict(sorted(pooled.items()))))
    target_counts, reference_counts = _tally(target.names, aliases), _tally(reference.names, aliases)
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
    own = [key for key in _tally(proposed, aliases) if key not in seen]
    return ([group(key, GroupSource.RANKED_ABOVE_REFERENCE) for key in raised]
            + [group(key, GroupSource.NAMED_IN_REPLIES if target_counts[key]
                     else GroupSource.NAMED_BY_REFERENCE_ONLY) for key in others]
            + [group(key, GroupSource.PROPOSED_BY_ELICITOR) for key in own])
