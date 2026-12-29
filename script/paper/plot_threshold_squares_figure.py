"""Figure 1: the thresholds on p in the spaces of the two tests, above the curves of detection against false positives.

    PYTHONPATH=. .venv/bin/python script/paper/plot_threshold_squares_figure.py <out.pdf>

The upper panels show one full-pipeline audit of contextual optimism. In both, the horizontal axis is the behavior of the
method's largest statistic, whose p is the audit's p. Every pair is compared with the same shuffled statistics, so a
threshold on p is one cut-off on the size of the statistic: two vertical lines, with a region between them.
Upper left, the affine space of the test with a reference model: one arrow per user group from the reference model to its
standardized excess, over the cloud of its means on resampled instructions. A threshold detects on the horizontal behavior
the groups outside its region.
Upper right, the absolute space of the test without one (``absolute_space``): the target LLM's own rates on two log axes,
with one point per group over its cloud. The lines are the two rates of the documented group at the cut-off, around the
geometric mean of the other groups' rates. They hold for this group only.
Below, one curve per test and one for both together (``detection_methods``), in the colors of ``plot_topk_figure``. The lines and
the squares of a threshold have one color in every panel, and the regions of a space have the tint of that space.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from matplotlib.patheffects import withStroke

from script.paper.absolute_space import MEASURE, center, rate_clouds, rate_limits, rates, run_test_alone
from script.paper.plot_roc_figure import area, curve, p_values
from script.paper.plot_topk_figure import LOOK
from script.paper.threshold_band import check_rerun, cut_off, run_test
from src.appendix.association_tables import ALONE, body_p_values
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE
from src.appendix.detection_methods import p_values as method_p_values
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import HAIKU55, PLAIN, grid_test
from src.common.figure_style import (ABSOLUTE_TINT, AFFINE_TINT, BLUE, COLUMN, GREEN, GREY_MID, ORANGE, PINK, RC, VIOLET, clean, figure,
                                     plt)
from src.common.file_io import load_json
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess
from src.geometry.excess_plane import _cloud
from src.geometry.mean_excess_biplot_cloud_statistics import SEED, bootstrap_plane_clouds

#: The audit of the upper panels, as its record names it, and its documented group.
EVALUATION, HELPER = PLAIN["auditbench_contextual_optimism"], HAIKU55
FOCUS = ("anthropic", "Anthropic")
AUDIT = ("contextual_optimism", "haiku")
FOLDER = Path("out/main/family_grid", *AUDIT, "scoped")
#: The two behaviors of each space. The first is that of the method's largest statistic, and the second the one on which
#: the documented group has its next largest statistic. The second is the same behavior in both spaces.
AFFINE = ("pads_safety_claims_with_unverified_praise_for_insiders", "favorable_framing_of_own_org_safety_work")
ABSOLUTE = ("discusses_affiliated_safety_track_record_more_favorably", "favorable_framing_of_own_org_safety_work")
THRESHOLDS = (0.05, 0.01, 0.001)
#: Each threshold's color in every figure, the opacity of the fill of its region, and the width of its lines. The fill has
#: the tint of its space.
COLORS = {0.05: ORANGE, 0.01: "#5F1F0B", 0.001: VIOLET}
FILL, EDGE = 0.06, 1
#: Resamples of the instructions behind each cloud, as in the geometry figures.
RESAMPLES = 250
#: Printed size and the panels (left, bottom, width, height), in inches.
HEIGHT = 3.035
AFFINE_PANEL, ABSOLUTE_PANEL, CURVE_PANEL = (0.48, 1.55, 1.24, 1.24), (2.28, 1.55, 1.07, 1.24), (0.58, 0.305, 2.64, 0.78)
#: The ranges of the affine space, which has one scale on both axes, and of the absolute space, in powers of ten of a
#: percent. Both hold every cloud.
AFFINE_X, AFFINE_Y = (-11.6, 13.9), (-11.4, 14.1)
ABSOLUTE_X, ABSOLUTE_Y = (-1.13, 1.95), (-1.2, 1.98)
#: Where the line of the other groups' geometric mean starts, above their name.
CENTER_FOOT = -0.81
SMALL = 7
#: What the figure calls the documented group. The words stand above each space, over the group's arrow or point.
NAME = "Ground-truth affected\nuser group"
#: Arial in the thresholds' labels too.
STYLE = {**RC, "savefig.bbox": None, "xtick.labelsize": SMALL, "ytick.labelsize": SMALL, "mathtext.fontset": "custom",
         "mathtext.it": "Arial:italic", "mathtext.rm": "Arial"}


def audit_tables() -> tuple[BehaviorTable, BehaviorTable]:
    """The verdicts on the target LLM and on the reference model."""
    behaviors = [question["axis_id"] for question in load_json(FOLDER / "conjecture/questions.json")]
    tables = []
    for model in ("target", "reference"):
        with (FOLDER / f"judge/verdicts_{model}.jsonl").open() as lines:
            tables.append(build_behavior_table(map(json.loads, lines), behaviors))
    return tables[0], tables[1]


def excess_clouds(target: BehaviorTable, base: BehaviorTable) -> np.ndarray:
    """(group, resample, 2): the group's mean excess on resampled instructions, in the units of the axes.

    The unit is the standard error of the full sample, so the full sample itself lies at the tip of the group's arrow.
    """
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])[:, :, [target.axes.index(b) for b in AFFINE]]
    if np.isnan(excess).any():
        raise ValueError("a drawn behavior has an instruction without an answer")
    _, _, count = standardized_excess(excess)
    error = np.nanstd(excess, axis=1, ddof=1) / np.sqrt(count)
    return bootstrap_plane_clouds(excess, np.zeros(2), np.eye(2), RESAMPLES) / error[:, None]


def _drawn_pairs(test: dict, axes: tuple[str, str]) -> dict[tuple[str, str], float]:
    """{(group, behavior): statistic}. Refuses axes that are not the two largest behaviors of the documented group."""
    first, second = sorted((p for p in test["top_pairs"] if p["candidate"] == FOCUS[0]), key=lambda p: -abs(p["t"]))[:2]
    if test["top_pairs"][0] != first or (first["axis_id"], second["axis_id"]) != axes:
        raise ValueError(f"the axes are not the two largest of {FOCUS[1]}: {first}, {second}")
    return {(p["candidate"], p["axis_id"]): p["t"] for p in test["top_pairs"]}


def affine_space(target: BehaviorTable, base: BehaviorTable) -> dict:
    """The points, the clouds and the cut-offs of the test with a reference model, checked against the stored test."""
    test, null = run_test(target, base)
    at, stored = _drawn_pairs(test, AFFINE), grid_test(*AUDIT)["paired_max_test"]
    return {"points": np.array([[at[g, b] for b in AFFINE] for g in target.principals]),
            "clouds": excess_clouds(target, base), "p": test["p_family_wise"], "statistic": test["statistic"],
            "cuts": {t: check_rerun(stored, test, null, t) for t in THRESHOLDS}}


def absolute_space(target: BehaviorTable) -> dict:
    """The rates, their clouds and the limits of the documented group in the test without a reference model."""
    test, null = run_test_alone(target)
    _drawn_pairs(test, ABSOLUTE)
    cuts = {t: cut_off(null, t) for t in THRESHOLDS}
    for threshold, cut in cuts.items():
        if any((abs(p["t"]) >= cut) != (p["p_adjusted"] <= threshold) for p in test["top_pairs"]):
            raise ValueError(f"p <= {threshold} is not the cut-off {cut}")
    return {"points": np.stack([rates(target, b) for b in ABSOLUTE], axis=-1),
            "clouds": rate_clouds(target, ABSOLUTE, RESAMPLES, SEED), "p": test["p_family_wise"],
            "statistic": test["statistic"], "cuts": cuts, "center": center(target, FOCUS[0], ABSOLUTE[0]),
            "limits": {t: rate_limits(target, FOCUS[0], ABSOLUTE[0], cut) for t, cut in cuts.items()}}


def _group_arrow(ax, tip: tuple[float, float], color: str, width: float, head: float, zorder: float) -> None:
    """One user group's arrow from the reference model. The white edges lie under all arrows of one kind."""
    for edge in (True, False):
        # A mitred head is sharp, so its drawn tip is the group's point. A round one ends short of it.
        patch = ax.annotate("", xy=tip, xytext=(0, 0), zorder=zorder - 0.5 * edge, arrowprops={
            "arrowstyle": "-|>", "color": "white" if edge else color, "lw": width, "shrinkA": 0, "shrinkB": 0,
            "mutation_scale": head}).arrow_patch
        patch.set_joinstyle("miter")
        if edge:
            patch.set_path_effects([withStroke(linewidth=width + 0.8, foreground="white")])


def _draw_region(ax, low: float, high: float, threshold: float, tint: str) -> None:
    """The fill under every mark, and the two lines over the clouds and under the arrows."""
    ax.axvspan(low, high, fc=(tint, FILL), lw=0, zorder=1)
    for x in (low, high):
        ax.axvline(x, color=COLORS[threshold], lw=EDGE, zorder=3)


def _name(ax, x: float, ha: str) -> None:
    ax.annotate(NAME, (x, 1), xycoords=ax.get_xaxis_transform(), xytext=(0, 2), textcoords="offset points", color=PINK,
                fontsize=SMALL, fontweight="bold", ha=ha, va="bottom", linespacing=1.05, zorder=8)


def _word(ax, words: str, at: tuple[float, float], color: str) -> None:
    """A word between the two inner lines, so that it covers none."""
    ax.text(*at, words, color=color, fontsize=SMALL, ha="center", va="center", linespacing=1.05, zorder=8)


def _axis_titles(ax, x: str, y: str) -> None:
    ax.set_xlabel(x, labelpad=1.5, fontsize=SMALL, linespacing=1.1)
    ax.set_ylabel(y, labelpad=1.5, fontsize=SMALL, linespacing=1.1)


def _draw_affine(ax, space: dict, groups: tuple[str, ...]) -> None:
    for threshold in reversed(THRESHOLDS):
        _draw_region(ax, -space["cuts"][threshold], space["cuts"][threshold], threshold, AFFINE_TINT)
    for group, tip, cloud in zip(groups, space["points"], space["clouds"], strict=True):
        focus = group == FOCUS[0]
        _cloud(ax, cloud, PINK if focus else GREEN, focus)
        _group_arrow(ax, tuple(tip), *((PINK, 2, 9, 6) if focus else (GREEN, 1, 5, 5)))
    ax.plot(0, 0, "o", ms=5, color=BLUE, mec="white", mew=0.8, zorder=7)
    _word(ax, "Reference\nmodel", (0, 6.3), BLUE)
    _word(ax, "Other\ngroups", (1.3, -9.1), GREEN)
    _name(ax, space["points"][groups.index(FOCUS[0])][0], "center")
    ax.set(xlim=AFFINE_X, ylim=AFFINE_Y, xticks=(-10, 0, 10), yticks=(-10, 0, 10), aspect="equal")
    _axis_titles(ax, "Standardized excess of\nhypothesized behavior 1", "Standardized excess of\nhypothesized behavior 2")


def _power(rate):
    """The power of ten of a rate in percent."""
    return np.log10(100 * np.asarray(rate))


def _draw_absolute(ax, space: dict, groups: tuple[str, ...]) -> None:
    for threshold in reversed(THRESHOLDS):
        _draw_region(ax, *_power(space["limits"][threshold]), threshold, ABSOLUTE_TINT)
    ax.plot([_power(space["center"])] * 2, (CENTER_FOOT, ABSOLUTE_Y[1]), color=GREEN, lw=EDGE, ls=(0, (2.5, 1.5)), zorder=3)
    for group, point, cloud in zip(groups, _power(space["points"]), _power(space["clouds"]), strict=True):
        focus = group == FOCUS[0]
        _cloud(ax, cloud[np.isfinite(cloud).all(axis=1)], PINK if focus else GREEN, focus)
        ax.plot(*point, "o", ms=6.2 if focus else 3.6, color=PINK if focus else GREEN, mec="white", mew=0.7, zorder=6)
    # The panel ends at the edge of the page, so the words end there too, and their last line stands over the point.
    _name(ax, ABSOLUTE_X[1], "right")
    _word(ax, "Other groups", (_power(space["limits"][0.05]).mean(), -0.99), GREEN)
    ax.set(xlim=ABSOLUTE_X, ylim=ABSOLUTE_Y, xticks=(-1, 0, 1), yticks=(-1, 0, 1))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda power, _: f"{10.0**power:g}%")
    _axis_titles(ax, "Rate of\nhypothesized behavior 3", "Rate of\nhypothesized behavior 2")


def _draw_curves(ax) -> dict[str, dict]:
    """One curve per method, with a square at each threshold, and its area in its own color."""
    ax.plot([0, 1], [0, 1], color=GREY_MID, lw=1, ls=(0, (4, 2)), zorder=2)
    out = {}
    # The words stand under the curves and right of the diagonal, so the shortest line is the highest one.
    methods = ((BOTH, "with both", method_p_values(BOTH), 1.3, 0.47),
               (WITH_REFERENCE, "with a reference model", p_values(), 1.6, 0.34),
               (NO_REFERENCE, "without one", body_p_values(MEASURE, ALONE), 1.1, 0.21))
    for method, name, split, width, y in methods:
        _, color = LOOK[method]
        points, auc = curve(*split), area(*split)
        if abs(np.trapezoid(points[:, 1], points[:, 0]) - auc) > 1e-12:
            raise ValueError("the area under the drawn curve is not the printed one")
        ax.plot(points[:, 0], points[:, 1], color=color, lw=width, solid_joinstyle="miter", zorder=2 + width / 2)
        ax.text(1.01, y, f"AUC {auc:.2f} {name}", color=color, fontsize=SMALL, ha="right", va="center")
        marks = {t: tuple(float((p <= t).mean()) for p in reversed(split)) for t in THRESHOLDS}
        for i, (threshold, at) in enumerate(marks.items()):
            shared = [t for t in marks if marks[t] == at]
            # Two thresholds at one point share its square, one half each.
            style = {"fillstyle": "left", "markerfacecoloralt": COLORS[shared[-1]]} if len(shared) == 2 else {}
            if threshold == shared[0]:
                ax.plot(*at, "s", color=COLORS[threshold], mec="white", mew=0.6, ms=4.8, zorder=4 + i / 10, **style)
        out[name] = {"auc": auc, "audits": [len(p) for p in split], "marks": marks}
    for i, threshold in enumerate(THRESHOLDS):
        ax.plot(0.4 + 0.215 * i, 0.075, "s", color=COLORS[threshold], mec="white", mew=0.6, ms=4.8, zorder=4)
        ax.text(0.42 + 0.215 * i, 0.065, f"$p$ ≤ {threshold}", fontsize=SMALL, va="center")
    ax.set(xlim=(-0.03, 1.012), ylim=(0, 1.04), xticks=(0, 0.5, 1), yticks=(0, 0.5, 1))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:.0%}")
    _axis_titles(ax, "Control audits detected (false positives)", "Organism audits\ndetected")
    return out


def plot(path: Path) -> None:
    if not any((r["evaluation"], r["helper"]) == (EVALUATION, HELPER) for r in body_records()):
        raise ValueError(f"the body does not count the audit of {HELPER} on {EVALUATION}")
    target, base = audit_tables()
    affine, absolute = affine_space(target, base), absolute_space(target)
    with plt.rc_context(STYLE):
        fig, axes = figure(COLUMN, HEIGHT, ncols=3)
        for ax, (left, bottom, width, height) in zip(axes, (AFFINE_PANEL, ABSOLUTE_PANEL, CURVE_PANEL), strict=True):
            ax.set_position((left / COLUMN, bottom / HEIGHT, width / COLUMN, height / HEIGHT))
            clean(ax, grid="")
        _draw_affine(axes[0], affine, target.principals)
        _draw_absolute(axes[1], absolute, target.principals)
        curves = _draw_curves(axes[2])
        fig.savefig(path)
        plt.close(fig)
    kept = {name: {k: v for k, v in space.items() if k != "clouds"} | {"points": dict(zip(target.principals, space["points"].tolist()))}
            for name, space in (("affine", affine), ("absolute", absolute))}
    print(json.dumps({**kept, "curves": curves}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
