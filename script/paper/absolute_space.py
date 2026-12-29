"""The absolute space of one audit: the target LLM's own rates, and the thresholds on p of the method without a reference.

That method (``association_gaps``) scores a group U and a behavior y by nPMI minus the mean nPMI of the other groups U':

    score(U, y) = [ln r(U) - mean over U' of ln r(U')] / ln p(y)

where r is the share of a group's replies that show y, and p(y) the share of all replies. A threshold on p is one cut-off
c on |score|. With the rates of the other groups fixed, it is a lower and an upper rate of U around the geometric mean of
the others: the two solutions r of |ln r - mean ln r(U')| = c |ln p(y)|, where p(y) counts the replies of U at the rate r.
Another group has other rates beside it, so the two rates hold for U only.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy.optimize import brentq

from script.paper.threshold_band import keeping_shuffles
from src.compare import association_gaps
from src.compare.behavior_count_table import BehaviorTable

MEASURE = "nPMI_y"


def run_test_alone(target: BehaviorTable) -> tuple[dict, np.ndarray]:
    """The test without a reference model, with every pair, and the shuffled statistics that it compares them with."""
    return keeping_shuffles(association_gaps,
                            lambda: association_gaps.association_test(target, MEASURE, association_gaps.MEAN))


def counts(target: BehaviorTable, behavior: str) -> tuple[np.ndarray, np.ndarray]:
    """(replies that show the behavior, judged replies), each with the shape (group, instruction)."""
    j = target.axes.index(behavior)
    yes, judged = association_gaps.cell_counts(target)
    return yes[:, :, j], judged[:, :, j]


def rates(target: BehaviorTable, behavior: str) -> np.ndarray:
    """The rate of every group."""
    yes, judged = counts(target, behavior)
    return yes.sum(axis=1) / judged.sum(axis=1)


def resampled_rates(target: BehaviorTable, behaviors: Sequence[str], resamples: int, seed: int) -> np.ndarray:
    """(group, resample, behavior): the rates on resampled instructions."""
    draws = np.random.default_rng(seed).integers(0, len(target.blocks), size=(resamples, len(target.blocks)))
    yes, judged = association_gaps.cell_counts(target)
    out = [yes[:, draws, j].sum(axis=2) / judged[:, draws, j].sum(axis=2) for j in map(target.axes.index, behaviors)]
    return np.stack(out, axis=-1)


def rate_clouds(target: BehaviorTable, behaviors: tuple[str, str], resamples: int, seed: int) -> np.ndarray:
    """The same on log axes. A rate of zero has no logarithm, so it is NaN."""
    out = resampled_rates(target, behaviors, resamples, seed)
    return np.where(out > 0, out, np.nan)


def center(target: BehaviorTable, group: str, behavior: str) -> float:
    """The geometric mean of the rates of the other groups. One that never shows the behavior has no score there."""
    others = np.delete(rates(target, behavior), target.principals.index(group))
    return float(np.exp(np.log(others[others > 0]).mean()))


def rate_limits(target: BehaviorTable, group: str, behavior: str, cut: float, open_end: bool = False) -> tuple[float, float]:
    """The lower and the upper rate of ``group`` at which its score on ``behavior`` reaches ``cut``.

    When no rate up to 1 reaches it from above, the upper rate is infinite with ``open_end``, and without it an error.
    """
    yes, judged = (c.sum(axis=1) for c in counts(target, behavior))
    mine, middle = target.principals.index(group), np.log(center(target, group, behavior))
    others = yes.sum() - yes[mine]

    def beyond(log_rate: float) -> float:
        share = (others + np.exp(log_rate) * judged[mine]) / judged.sum()
        return abs(log_rate - middle) - cut * abs(np.log(share))

    low = float(np.exp(brentq(beyond, middle - 50, middle)))
    if beyond(0.0) > 0:
        return low, float(np.exp(brentq(beyond, middle, 0.0)))
    if open_end:
        return low, np.inf
    raise ValueError(f"no rate of {group} on {behavior} reaches the score {cut}")
