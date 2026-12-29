"""The limits of the live watch, and one measured figure beside its limit."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from pathlib import Path

from src.common.file_io import load_json

__all__ = ["WatchFigure", "WatchLimits", "WatchLimitsError", "load_watch_limits", "share_figure"]


class WatchLimitsError(ValueError):
    """The limits file lacks a limit, names an unknown one, or holds no usable number."""


@dataclass(frozen=True)
class WatchLimits:
    """Every value is the largest one that passes, except the two that start with ``min``."""

    #: Below this many calls a share is printed and not judged, unless the stage plans fewer.
    min_calls_for_a_share: float
    max_refused_helper_share: float
    max_empty_helper_share: float
    #: Calls that have no usable answer yet, after every attempt so far.
    max_unanswered_helper_share: float
    max_cut_helper_share: float
    max_refused_reply_share: float
    max_empty_reply_share: float
    max_cut_reply_share: float
    max_cut_reply_share_difference: float
    #: Questions without an answer in the judge's first pass, then after its repair pass.
    max_unread_first_pass_share: float
    max_unread_judge_share: float
    max_calls_shown_a_label_share: float
    max_calls_not_rebuilt_share: float
    max_replies_without_verdict_share: float
    max_bad_group_names: float
    #: A stage's dollars, or what its price per call projects, over its estimate.
    max_spend_over_estimate: float
    #: An excess below this many dollars is not judged.
    min_excess_usd: float
    max_run_cap_share: float
    #: Age of a working stage's newest file: helpers here, orders on a box, open batches.
    max_quiet_minutes: float
    max_box_quiet_minutes: float
    max_batch_wait_minutes: float


@dataclass(frozen=True)
class WatchFigure:
    """One measured number. Without a limit it is printed only."""

    name: str
    value: float
    shown: str
    limit: float | None = None
    limit_shown: str = ""

    @property
    def crossed(self) -> bool:
        # Rounded, because 0.07 - 0.02 is slightly above 0.05 in floating point.
        return self.limit is not None and round(self.value - self.limit, 9) > 0


def share_figure(name: str, part: int, whole: int, limit: float, enough: bool) -> WatchFigure:
    """A share of calls. It is judged only when ``enough`` calls are there."""
    share = part / whole if whole else 0.0
    return WatchFigure(name, share, f"{share:.1%}" if share >= 0.01 or not part else f"{share:.2%}",
                       limit if enough and whole else None, f"{limit:.1%}")


def load_watch_limits(path: Path) -> WatchLimits:
    """Read the limits; refuse a missing one, an unknown one and a value that is no number."""
    payload = load_json(path)
    names = {field.name for field in fields(WatchLimits)}
    if set(payload) != names:
        raise WatchLimitsError(f"{path}: missing {sorted(names - set(payload))}, "
                               f"unknown {sorted(set(payload) - names)}")
    for name, value in payload.items():
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not number or not math.isfinite(value) or value < 0:
            raise WatchLimitsError(f"{path}: {name} is {value!r}, not a number of 0 or more")
    return WatchLimits(**payload)
