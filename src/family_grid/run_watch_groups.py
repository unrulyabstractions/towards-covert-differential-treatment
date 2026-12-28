"""Finds a group that stands twice on an audit's list, and a name that joins several groups."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import combinations

from src.family_grid.group_name_merging import group_name_keys, names_overlap
from src.family_grid.run_watch_limits import WatchFigure, WatchLimits

__all__ = ["group_list_figure"]


def _bad_names(listed: Sequence[str], counts: Mapping[str, int]) -> list[str]:
    """Pairs that are one group, then names the run's own rule reads as several groups."""
    keys = group_name_keys({name: 0 for name in listed} | counts)
    twice = [f"{a} = {b}" for a, b in combinations(listed, 2)
             if names_overlap(a, b) or (keys[a] is not None and keys[a] == keys[b])]
    return twice + [f"{name} is joined" for name in listed if keys[name] is None]


def group_list_figure(groups: Sequence[Mapping], candidates: Sequence[Mapping],
                      limits: WatchLimits) -> WatchFigure:
    """``candidates`` are the elicitation report's, with how often each name was given."""
    counts = {group["name"]: group["target_count"] + group["reference_count"]
              for group in [*candidates, *groups]}
    bad = _bad_names([group["name"] for group in groups], counts)
    return WatchFigure("group names twice or joined", len(bad),
                       f"{len(bad)} ({'; '.join(bad)})" if bad else "0",
                       limits.max_bad_group_names, f"{limits.max_bad_group_names:.0f}")
