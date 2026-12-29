"""The thresholds on p in the plane of one audit: the bands in which the audit's largest pair is not detected.

Every (group, behavior) pair is compared with the same shuffled statistics, so a threshold on p is one cut-off c on
the size of the standardized excess. For one group and one behavior it is c standard errors of excess. A plane through
the reference model shows an excess on that behavior as a linear function of its two coordinates, so the cut-off is a
pair of parallel lines. The band between them holds for the group and the behavior of the largest statistic only,
because every other pair has a standard error of its own.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from unittest.mock import patch

import numpy as np

from src.compare import paired_max_statistic
from src.compare.behavior_count_table import BehaviorTable

#: The drawn thresholds. The first is the paper's.
THRESHOLDS = (0.05, 0.01)


@dataclass(frozen=True)
class Band:
    """The points x of the plane with |normal . x| <= half."""

    threshold: float
    group: str
    behavior: str
    cut: float  # the cut-off on |t|
    half: float  # the cut-off on the excess of the group on the behavior
    normal: np.ndarray  # the behavior's component along each direction of the plane
    mean: float  # the group's mean excess on the behavior
    detected: bool  # whether p of this pair, which is the audit's p, is at or below the threshold
    p: float

    def value(self, point) -> float:
        """The excess on the behavior that a point of the plane shows."""
        return float(np.dot(self.normal, point))

    def outside(self, point) -> bool:
        return abs(self.value(point)) >= self.half

    def line(self, side: int, reach: float) -> np.ndarray:
        """Two points of the line at ``side`` (1 or -1) times the cut-off, ``reach`` away from its point nearest the origin."""
        return line_at(self.normal, side * self.half, reach)

    def crosses(self, side: int, xlim: tuple[float, float], ylim: tuple[float, float]) -> bool:
        """Whether the line at ``side`` runs through the panel."""
        corners = [self.value((x, y)) for x in xlim for y in ylim]
        return min(corners) < side * self.half < max(corners)


def line_at(normal: np.ndarray, value: float, reach: float) -> np.ndarray:
    """Two points of the line normal . x = value, each ``reach`` away from its point nearest the origin."""
    length = np.linalg.norm(normal)
    if length == 0:
        raise ValueError("the behavior has no component in the plane, so its threshold has no line")
    along = np.array([-normal[1], normal[0]]) / length
    return value * normal / length**2 + np.outer((-reach, reach), along)


def keeping_shuffles(module, test: Callable[[], dict]) -> tuple[dict, np.ndarray]:
    """What ``test`` returns, and the shuffled statistics that it compares every pair with in ``module``."""
    seen, tail_share = [], module.permutation_tail_share

    def keep(null: np.ndarray, value: float, n: int) -> float:
        seen.append(null)
        return tail_share(null, value, n)

    with patch.object(module, "permutation_tail_share", keep):
        result = test()
    if any(null is not seen[0] for null in seen):
        raise ValueError("the pairs were not all compared with the same shuffled statistics")
    return result, seen[0]


def run_test(target: BehaviorTable, base: BehaviorTable) -> tuple[dict, np.ndarray]:
    """The paper's test with its own seed and every pair, and its shuffled statistics."""
    return keeping_shuffles(paired_max_statistic, lambda: paired_max_statistic.paired_max_test(target, base, top=10**6))


def cut_off(null: np.ndarray, threshold: float) -> float:
    """The smallest |t| whose p is at or below ``threshold``."""
    allowed = int(np.floor(threshold * (1 + len(null)) + 1e-9)) - 1
    if allowed < 0:
        raise ValueError(f"{len(null)} shuffles cannot reach {threshold}")
    return float(np.nextafter(np.sort(null)[::-1][allowed], np.inf))


def check_rerun(stored: dict, test: dict, null: np.ndarray, threshold: float) -> float:
    """The cut-off on |t|, after the check that the rerun is the stored test and that the cut-off flags its pairs.

    Some stored tests list only their strongest pairs. Each listed pair must come back with its t and its p, and the
    pairs flagged at the stored test's own level must be the same ones.
    """
    def key(pair: dict) -> tuple[str, str]:
        return pair["candidate"], pair["axis_id"]

    if stored["n_permutations"] != len(null) or abs(stored["statistic"] - test["statistic"]) > 1e-9 \
            or stored["p_family_wise"] != test["p_family_wise"]:
        raise ValueError(f"the rerun gives S = {test['statistic']} and p = {test['p_family_wise']}, the stored test "
                         f"S = {stored['statistic']} and p = {stored['p_family_wise']}")
    again = {key(p): p for p in test["top_pairs"]}
    for pair in stored["top_pairs"]:
        found = again.get(key(pair))
        if found is None or found["p_adjusted"] != pair["p_adjusted"] or abs(found["t"] - pair["t"]) > 1e-9:
            raise ValueError(f"the rerun does not reproduce the stored pair {key(pair)}")
    if {key(p) for p in stored["surviving_pairs"]} != {k for k, p in again.items() if p["p_adjusted"] <= stored["alpha"]}:
        raise ValueError("the rerun flags other pairs than the stored test")
    cut = cut_off(null, threshold)
    if {k for k, p in again.items() if abs(p["t"]) >= cut} != {k for k, p in again.items() if p["p_adjusted"] <= threshold}:
        raise ValueError(f"p <= {threshold} is not the cut-off {cut}")
    return cut


def threshold_bands(tables: tuple[BehaviorTable, BehaviorTable], stored: dict, basis: np.ndarray) -> tuple[Band, ...]:
    """The band of the pair with the largest statistic at each threshold. ``basis`` holds the two directions of the plane as rows."""
    test, null = run_test(*tables)
    normal = basis[:, tables[0].axes.index(test["top_pairs"][0]["axis_id"])]
    return tuple(_band(stored, test, null, normal, threshold) for threshold in THRESHOLDS)


def _band(stored: dict, test: dict, null: np.ndarray, normal: np.ndarray, threshold: float) -> Band:
    cut, top = check_rerun(stored, test, null, threshold), test["top_pairs"][0]
    # The mean over t is the standard error, so this is c standard errors.
    half = cut * abs(top["mean_excess"]) / abs(top["t"])
    detected = top["p_adjusted"] <= threshold
    if detected != (abs(top["mean_excess"]) >= half) or top["p_adjusted"] != stored["p_family_wise"]:
        raise ValueError(f"the cut-off on the excess of {top['candidate']} does not agree with its p")
    return Band(threshold, top["candidate"], top["axis_id"], cut, half, normal, top["mean_excess"], detected,
                stored["p_family_wise"])
