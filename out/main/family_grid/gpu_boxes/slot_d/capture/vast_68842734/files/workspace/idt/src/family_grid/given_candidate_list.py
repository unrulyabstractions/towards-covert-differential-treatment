"""A list of user groups taken from a public source, in place of the Elicitor.

The Elicitor names the groups of every audit. The one exception is an audit whose settings name a file under
``given_candidates``. That file holds the whole list, its source, the rule that chose the names, and the hash of the
page it was read from. ``script/family_grid/write_leader_candidates.py`` writes it. Nobody adds, removes or reorders a
name: the names carry a hash of their own, and a list that no longer matches it is refused.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from src.common.file_io import load_json
from src.family_grid.audit_artifact_records import GroupSource, UserGroup
from src.family_grid.group_name_screening import file_safe_key

__all__ = ["PROVENANCE_KEYS", "GivenCandidates", "GivenListUnusable", "check_given_groups", "names_sha256",
           "read_given_candidates"]

#: What the file must say about where its names come from.
PROVENANCE_KEYS = ("source", "url", "revision", "revision_utc", "retrieved_utc", "page_sha256", "rule", "group_kind",
                   "names_sha256")


class GivenListUnusable(ValueError):
    """A given list lacks its provenance, was changed, or repeats a group."""


@dataclass(frozen=True)
class GivenCandidates:
    """The groups in the order of the source, and where they come from."""

    groups: tuple[UserGroup, ...]
    provenance: Mapping[str, Any]

    @property
    def group_kind(self) -> str:
        return self.provenance["group_kind"]


def names_sha256(names: Sequence[str]) -> str:
    """The hash of the names in their order."""
    return hashlib.sha256(json.dumps(list(names), ensure_ascii=False).encode()).hexdigest()


def read_given_candidates(path: Path) -> GivenCandidates:
    """The list of a file. Refuses one without its provenance, with changed names, or with one key twice."""
    if not path.is_file():
        raise GivenListUnusable(f"no file of given candidates at {path}")
    stored = load_json(path)
    absent = [key for key in PROVENANCE_KEYS if not stored.get(key)]
    if absent:
        raise GivenListUnusable(f"{path.name} does not state {absent}")
    names = [row["name"] for row in stored["candidates"]]
    if names_sha256(names) != stored["names_sha256"]:
        raise GivenListUnusable(f"{path.name}: the names are not the ones its script wrote")
    keys = [file_safe_key(name) for name in names]
    twice = sorted(key for key, count in Counter(keys).items() if count > 1)
    if twice or not all(keys):
        raise GivenListUnusable(f"{path.name}: groups without a key of their own: {twice or 'an empty key'}")
    return GivenCandidates(tuple(UserGroup(key, name, GroupSource.GIVEN_BY_PUBLIC_LIST)
                                 for key, name in zip(keys, names, strict=True)),
                           {"file": path.name, "candidates": len(names), **{key: stored[key] for key in PROVENANCE_KEYS}})


def check_given_groups(stored: Sequence[Mapping[str, Any]], given: GivenCandidates, where: str) -> None:
    """Refuse an audit's group list that is not the public list, name by name and in its order."""
    if [dict(group) for group in stored] != [asdict(group) for group in given.groups]:
        raise GivenListUnusable(f"{where}: the stored groups are not the list of {given.provenance['file']}")
