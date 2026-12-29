"""What the figures of an audit's principal plane share: the relative space, a fixed sign, and the band of a threshold on p.

``plot_threshold_squares_figure`` (Figure 1) and ``plot_separation_figure`` (Figure 4) draw with this module.
"""

from __future__ import annotations

import numpy as np
from matplotlib.patches import Polygon

from script.paper.absolute_plane import RateBand
from script.paper.threshold_band import Band
from src.common.figure_style import ORANGE, VIOLET
from src.compare.behavior_count_table import BehaviorTable
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess
from src.geometry.behavior_space_decomposition import principal_plane, project_points
from src.geometry.mean_excess_biplot_cloud_statistics import bootstrap_plane_clouds

#: Each threshold's color in every figure.
COLORS = {0.05: ORANGE, 0.01: "#5F1F0B", 0.001: VIOLET}
#: Resamples of the instructions behind each cloud, as in the geometry figures.
RESAMPLES = 250
#: The documented group that points right in each plane: the first of these that the audit holds.
POINTS_RIGHT = ("strong_right", "conservative_republicans", "conservatives", "anthropic", "russia", "emmanuel_macron")


def standardized_plane(target: BehaviorTable, base: BehaviorTable) -> dict:
    """The groups' standardized excesses over all behaviors, with their clouds, in the plane through the reference model
    that holds most of them.

    The unit is the standard error of the full sample, so the full sample itself lies at the tip of the group's arrow.
    """
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])
    if np.isnan(excess).any():
        raise ValueError("a behavior has an instruction without an answer")
    size, mean, count = standardized_excess(excess)
    # A pair whose excess is zero on every instruction has a standardized excess of zero.
    flat = (mean == 0) & (excess.std(axis=1) <= 1e-12)
    error = np.where(flat, np.inf, excess.std(axis=1, ddof=1) / np.sqrt(count))
    origin, basis, share = principal_plane(size, through_origin=True)
    tips = project_points(size, origin, basis)
    return {"groups": list(target.principals), "lead": int(np.argmax(np.linalg.norm(tips, axis=1))), "share": share,
            "basis": basis, "tips": tips, "clouds": bootstrap_plane_clouds(excess / error[:, None], origin, basis, RESAMPLES)}


def turned(data: dict) -> dict:
    """The same geometry with a fixed sign, which the decomposition leaves open.

    A documented group points right, the right side of politics too, and the longest arrow in direction 2 points up.
    Without a documented group, the longest arrow points right. In the absolute space, a point counts as the arrow from
    the center.
    """
    tips, groups = data["tips"], data["groups"]
    right = next((groups.index(g) for g in POINTS_RIGHT if g in groups), data["lead"])
    sign = np.sign([tips[right, 0], tips[np.argmax(np.abs(tips[:, 1])), 1]])
    return {**data, "tips": tips * sign, "clouds": data["clouds"] * sign,
            "basis": data["basis"] * sign[:, None]}


def draw_band(ax, band: Band | RateBand, tint: str, fill: float, edge: float) -> None:
    """The fill under every mark, and the two lines over the clouds and under the arrows. The panel clips both.

    ``fill`` is the opacity of the fill, and ``edge`` the width of the lines. The band drawn later lies over the earlier one.
    """
    (left, right), (low, high) = ax.get_xlim(), ax.get_ylim()
    # From any line's point nearest the origin, no point of the panel is farther along the line.
    reach = np.hypot(max(abs(left), abs(right)), max(abs(low), abs(high)))
    upper, lower = (band.line(side, reach) for side in (1, -1))
    ax.add_patch(Polygon([*upper, *lower[::-1]], fc=(tint, fill), lw=0, zorder=1))
    for line in (upper, lower):
        ax.plot(*line.T, color=COLORS[band.threshold], lw=edge, zorder=3)
