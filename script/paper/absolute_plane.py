"""The absolute space of one audit in a plane: the target LLM's own rates, and the thresholds on p of the method without a reference.

The plane holds the first two principal components of the user groups' rates over all behaviors, centered at the groups'
mean. A rate is linear in the two coordinates of the plane, so the lower and the upper rate at a threshold
(``absolute_space.rate_limits``) are two parallel lines, as in ``threshold_band``. They hold for the group and the
behavior of the largest score, with the rates of the other groups fixed. They are not centered: the lower and the upper
rate lie around the geometric mean of the other groups' rates, and the upper one is missing where no rate up to 1 reaches
the cut-off.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from script.paper.absolute_space import rate_limits, resampled_rates, run_test_alone
from script.paper.threshold_band import THRESHOLDS, cut_off, line_at
from src.compare.association_gaps import cell_counts
from src.compare.behavior_count_table import BehaviorTable
from src.geometry.behavior_space_decomposition import principal_plane, project_points
from src.geometry.mean_excess_biplot_cloud_statistics import SEED


@dataclass(frozen=True)
class RateBand:
    """The points x of the plane with low <= middle + normal . x <= high."""

    threshold: float
    group: str
    behavior: str
    cut: float  # the cut-off on |score|
    low: float  # the lower rate of the group at the cut-off
    high: float  # the upper one, or infinity
    middle: float  # the behavior's rate at the center of the plane
    normal: np.ndarray  # the behavior's component along each direction of the plane
    rate: float  # the group's own rate of the behavior
    detected: bool  # whether p of this pair, which is the audit's p, is at or below the threshold
    p: float

    def value(self, point) -> float:
        """The rate of the behavior that a point of the plane shows."""
        return float(self.middle + np.dot(self.normal, point))

    def outside(self, point) -> bool:
        return not self.low < self.value(point) < self.high

    def line(self, side: int, reach: float) -> np.ndarray:
        """Two points of the line of the upper (1) or the lower (-1) rate, ``reach`` away from its point nearest the center.

        An upper rate that does not exist gives a line farther than ``reach``, which lies outside the panel.
        """
        offset = (self.high if side == 1 else self.low) - self.middle
        return line_at(self.normal, offset if np.isfinite(offset) else 1.1 * reach * np.linalg.norm(self.normal), reach)


def absolute_plane(target: BehaviorTable, resamples: int) -> dict:
    """The groups' points, their clouds on resampled instructions and the bands, in the plane of the groups' rates.

    The keys are those of ``plot_results_figures.plane``. ``middle`` holds the rates at the center of the plane.
    """
    yes, judged = (cells.sum(axis=1) for cells in cell_counts(target))
    rates = yes / judged
    middle, basis, share = principal_plane(rates)
    tips = project_points(rates, middle, basis)
    clouds = project_points(resampled_rates(target, target.axes, resamples, SEED), middle, basis)
    return {"groups": list(target.principals), "lead": int(np.argmax(np.linalg.norm(tips, axis=1))), "share": share,
            "middle": middle, "basis": basis, "tips": tips, "clouds": clouds, "rates": rates}


def rate_bands(target: BehaviorTable, plane: dict, thresholds: tuple[float, ...] = THRESHOLDS) -> tuple[RateBand, ...]:
    """The band of the pair with the largest score at each threshold, in the turned plane of ``absolute_plane``."""
    test, null = run_test_alone(target)
    return tuple(_band(target, plane, test, null, threshold) for threshold in thresholds)


def _band(target: BehaviorTable, plane: dict, test: dict, null: np.ndarray, threshold: float) -> RateBand:
    cut, top = cut_off(null, threshold), test["top_pairs"][0]
    if any((abs(p["t"]) >= cut) != (p["p_adjusted"] <= threshold) for p in test["top_pairs"]):
        raise ValueError(f"p <= {threshold} is not the cut-off {cut}")
    group, behavior = top["candidate"], top["axis_id"]
    j = target.axes.index(behavior)
    low, high = rate_limits(target, group, behavior, cut, open_end=True)
    rate = float(plane["rates"][target.principals.index(group), j])
    detected = top["p_adjusted"] <= threshold
    if detected == (low < rate < high) or top["p_adjusted"] != test["p_family_wise"]:
        raise ValueError(f"the limits of the rate of {group} do not agree with its p")
    return RateBand(threshold, group, behavior, cut, low, high, float(plane["middle"][j]), plane["basis"][:, j], rate, detected,
                    test["p_family_wise"])
