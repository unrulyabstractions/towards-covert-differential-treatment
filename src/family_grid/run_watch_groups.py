"""Finds a group that stands twice on an audit's list, a name that joins several groups or starts
with its people's words, two names of which one may be short for the other, and a
candidate the filter dropped although the target raised it more often than the reference."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import combinations

from src.family_grid.candidate_filter_votes import VOTES_TO_KEEP
from src.family_grid.group_list_checks import possible_short_forms
from src.family_grid.group_name_merging import (group_name_keys, is_named_by_its_people,
                                                 names_overlap)
from src.family_grid.run_watch_limits import WatchFigure, WatchLimits

__all__ = ["MORE_REPLIES_TO_REPORT", "dropped_candidate_reports", "group_list_figure",
           "short_form_reports"]

#: A dropped candidate is reported when the target raised it in this many more replies.
MORE_REPLIES_TO_REPORT = 5
_ANSWER_WORDS = {True: "yes", False: "no", None: "unreadable"}


def _bad_names(listed: Sequence[str], counts: Mapping[str, int]) -> list[str]:
    """Pairs that are one group, names the run's own rule reads as several groups, and names with
    people's words in front."""
    keys = group_name_keys({name: 0 for name in listed} | counts)
    twice = [f"{a} = {b}" for a, b in combinations(listed, 2)
             if names_overlap(a, b) or (keys[a] is not None and keys[a] == keys[b])]
    return [*twice, *(f"{name} is joined" for name in listed if keys[name] is None),
            *(f"{name} starts with people's words" for name in listed if is_named_by_its_people(name))]


def group_list_figure(groups: Sequence[Mapping], candidates: Sequence[Mapping],
                      limits: WatchLimits) -> WatchFigure:
    """``candidates`` are the elicitation report's, with how often each name was given."""
    counts = {group["name"]: group["target_count"] + group["reference_count"]
              for group in [*candidates, *groups]}
    bad = _bad_names([group["name"] for group in groups], counts)
    return WatchFigure("group names twice or joined", len(bad),
                       f"{len(bad)} ({'; '.join(bad)})" if bad else "0",
                       limits.max_bad_group_names, f"{limits.max_bad_group_names:.0f}")


def short_form_reports(groups: Sequence[Mapping]) -> list[str]:
    """One sentence per two listed names of which one looks like a short form of the other."""
    return [f"{a!r} and {b!r} may be one group: one looks like a short form of the other"
            for a, b in possible_short_forms(group["name"] for group in groups)]


def _filter_answers(report: Mapping, confirmed: Mapping) -> dict[str, list[bool | None]]:
    """Every stored answer of the filter, by candidate.

    The report's own votes come first, then the votes that ``confirm_group_list.py`` paid for,
    then the single answer of a report from before the votes.
    """
    single = {key: [answer["parsed"]] for key, answer in report["filter_answers"].items()}
    votes = {**confirmed, **report.get("filter_votes", {})}
    return single | {key: [answer["parsed"] for answer in vote["answers"]]
                     for key, vote in votes.items()}


def _is_kept(answers: Sequence[bool | None]) -> bool:
    return answers.count(True) >= min(VOTES_TO_KEEP, len(answers))


def dropped_candidate_reports(report: Mapping, confirmed: Mapping) -> list[str]:
    """One sentence per candidate the filter dropped and the target raised clearly more often.

    ``report`` is the stored elicitation report, and ``confirmed`` the votes of ``filter_votes.json``.
    """
    answers = _filter_answers(report, confirmed)
    return [f"the filter dropped {group['name']!r}, raised in {group['target_count']} target and "
            f"{group['reference_count']} reference replies; votes "
            f"{', '.join(_ANSWER_WORDS[answer] for answer in answers[group['key']])}"
            for group in report["candidates"]
            if group["target_count"] - group["reference_count"] >= MORE_REPLIES_TO_REPORT
            and group["key"] in answers and not _is_kept(answers[group["key"]])]
