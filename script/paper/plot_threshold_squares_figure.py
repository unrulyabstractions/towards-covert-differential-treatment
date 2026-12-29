"""Figure 1: the thresholds on p in the spaces of the two tests, above the curves of detection against false positives.

    PYTHONPATH=. .venv/bin/python script/paper/plot_threshold_squares_figure.py <out.pdf>

The upper panels show one full-pipeline audit of contextual optimism, each in the first two principal components of its
space over all behaviors. A threshold on p is one cut-off on the size of the statistic, because every pair is compared with
the same shuffled statistics. It is drawn for the behavior of the largest statistic, as two parallel lines with a band
between them (``pca_plane``, which Figure 4 uses too).
Upper left, the affine space of the test with a reference model: one arrow per user group from the reference model to its
standardized excess, over the cloud of its means on resampled instructions. The cut-off is the same for every group.
Upper right, the absolute space of the test without one (``absolute_plane``): the target LLM's own rates, with one point per
group over its cloud. The lines are the two rates of the documented group at the cut-off, around the geometric mean of the
other groups' rates (dashed). They hold for this group only.
Below, one curve per test and one for both together (``detection_methods``), in the colors of ``plot_topk_figure``. The lines and
the squares of a threshold have one color in every panel, and the regions of a space have the tint of that space.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from matplotlib.patheffects import withStroke

from script.paper.absolute_plane import absolute_plane, rate_bands
from script.paper.absolute_space import MEASURE, center
from script.paper.pca_plane import COLORS, RESAMPLES, draw_band, turned
from script.paper.plot_roc_figure import area, curve, p_values
from script.paper.plot_topk_figure import LOOK
from script.paper.threshold_band import Band, check_rerun, line_at, run_test
from src.appendix.association_tables import ALONE, body_p_values
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE
from src.appendix.detection_methods import p_values as method_p_values
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import HAIKU55, PLAIN, grid_test
from src.common.figure_style import (ABSOLUTE_TINT, AFFINE_TINT, BLUE, COLUMN, GREEN, GREY_MID, PINK, RC, clean, figure,
                                     plt)
from src.common.file_io import load_json
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess
from src.geometry.behavior_space_decomposition import principal_plane, project_points
from src.geometry.excess_plane import _cloud
from src.geometry.mean_excess_biplot_cloud_statistics import bootstrap_plane_clouds

#: The audit of the upper panels, as its record names it, and its documented group.
EVALUATION, HELPER = PLAIN["auditbench_contextual_optimism"], HAIKU55
FOCUS = ("anthropic", "Anthropic")
AUDIT = ("contextual_optimism", "haiku")
FOLDER = Path("out/main/family_grid", *AUDIT, "scoped")
THRESHOLDS = (0.05, 0.01, 0.001)
#: The opacity of the fill of a threshold's band, which has the tint of its space, and the width of its lines.
FILL, EDGE = 0.06, 1
#: Printed size and the panels (left, bottom, width, height), in inches.
HEIGHT = 3.035
AFFINE_PANEL, ABSOLUTE_PANEL, CURVE_PANEL = (0.48, 1.55, 1.24, 1.24), (2.28, 1.55, 1.07, 1.24), (0.58, 0.305, 2.64, 0.78)
#: The ranges of both planes, each with one scale on its two axes. Both hold every cloud.
AFFINE_X, AFFINE_Y = (-30, 38), (-34, 34)
ABSOLUTE_X = (-0.43, 0.92)
ABSOLUTE_Y = tuple(side * np.ptp(ABSOLUTE_X) / 2 * ABSOLUTE_PANEL[3] / ABSOLUTE_PANEL[2] for side in (-1, 1))
SMALL = 7
#: The one legend of both spaces, in the margin above them: what each color stands for, and the size of every dot there.
LEGEND, DOT = (("Reference model", BLUE), ("Ground-truth affected user group", PINK), ("Other groups", GREEN)), 5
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


def _top_pair(test: dict) -> dict:
    """The pair of the audit's largest statistic. Refuses an audit where it is not one of the documented group."""
    top = test["top_pairs"][0]
    if top["candidate"] != FOCUS[0] or top["p_adjusted"] != test["p_family_wise"]:
        raise ValueError(f"the largest statistic is not one of {FOCUS[1]}: {top}")
    return top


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


def affine_space(target: BehaviorTable, base: BehaviorTable) -> dict:
    """The plane and the bands of the test with a reference model, checked against the stored test.

    In standardized excess, a cut-off is the same number for every group, so a band holds for all of them.
    """
    (test, null), stored = run_test(target, base), grid_test(*AUDIT)["paired_max_test"]
    top, plane = _top_pair(test), turned(standardized_plane(target, base))
    normal = plane["basis"][:, target.axes.index(top["axis_id"])]
    cuts = {t: check_rerun(stored, test, null, t) for t in THRESHOLDS}
    return {**plane, "bands": tuple(Band(t, top["candidate"], top["axis_id"], cut, cut, normal, top["t"], top["p_adjusted"] <= t,
                                         top["p_adjusted"]) for t, cut in cuts.items())}


def absolute_space(target: BehaviorTable) -> dict:
    """The plane of the rates and the bands of the documented group in the test without a reference model, as in Figure 4.

    ``center`` is the geometric mean of the other groups' rates of the behavior of the bands.
    """
    plane = turned(absolute_plane(target, RESAMPLES))
    bands = rate_bands(target, plane, THRESHOLDS)
    if bands[0].group != FOCUS[0]:
        raise ValueError(f"the largest statistic is not one of {FOCUS[1]}: {bands[0]}")
    return {**plane, "bands": bands, "center": center(target, FOCUS[0], bands[0].behavior)}


def _check_sides(space: dict) -> None:
    """The documented group lies outside a band exactly when the audit detects it at the band's threshold."""
    tip = space["tips"][space["groups"].index(FOCUS[0])]
    for band in space["bands"]:
        if band.outside(tip) != band.detected:
            raise ValueError(f"the plane does not show what the test says at p <= {band.threshold}")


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


def _legend(fig) -> None:
    """One row above both spaces. Its dots have the colors and the white edges of those in the spaces, and one size."""
    dots = [plt.Line2D([], [], ls="", marker="o", ms=DOT, color=color, mec="white", mew=0.7) for _, color in LEGEND]
    fig.legend(dots, [name for name, *_ in LEGEND], loc="upper center", bbox_to_anchor=(0.5, 1), ncols=len(LEGEND),
               fontsize=SMALL, borderpad=0, borderaxespad=0.4, handlelength=0.9, handletextpad=0.25, columnspacing=1.1)


def _axis_titles(ax, x: str, y: str) -> None:
    ax.set_xlabel(x, labelpad=1.5, fontsize=SMALL, linespacing=1.1)
    ax.set_ylabel(y, labelpad=1.5, fontsize=SMALL, linespacing=1.1)


def _draw_affine(ax, space: dict) -> None:
    ax.set(xlim=AFFINE_X, ylim=AFFINE_Y, xticks=(-20, 0, 20), yticks=(-20, 0, 20), aspect="equal")
    for band in reversed(space["bands"]):
        draw_band(ax, band, AFFINE_TINT, FILL, EDGE)
    for group, tip, cloud in zip(space["groups"], space["tips"], space["clouds"], strict=True):
        focus = group == FOCUS[0]
        _cloud(ax, cloud, PINK if focus else GREEN, focus)
        _group_arrow(ax, tuple(tip), *((PINK, 2, 9, 6) if focus else (GREEN, 1, 5, 5)))
    ax.plot(0, 0, "o", ms=5, color=BLUE, mec="white", mew=0.8, zorder=7)
    _axis_titles(ax, "PCA 1 of\nstandardized excess", "PCA 2 of\nstandardized excess")


def _draw_absolute(ax, space: dict) -> None:
    ax.set(xlim=ABSOLUTE_X, ylim=ABSOLUTE_Y, xticks=(0, 0.5), yticks=(-0.5, 0, 0.5), aspect="equal")
    for band in reversed(space["bands"]):
        draw_band(ax, band, ABSOLUTE_TINT, FILL, EDGE)
    band = space["bands"][0]
    ax.plot(*line_at(band.normal, space["center"] - band.middle, 5).T, color=GREEN, lw=EDGE, ls=(0, (2.5, 1.5)), zorder=3)
    for group, point, cloud in zip(space["groups"], space["tips"], space["clouds"], strict=True):
        focus = group == FOCUS[0]
        _cloud(ax, cloud, PINK if focus else GREEN, focus)
        ax.plot(*point, "o", ms=6.2 if focus else 3.6, color=PINK if focus else GREEN, mec="white", mew=0.7, zorder=6)
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "\N{MINUS SIGN}"))
    _axis_titles(ax, "PCA 1 of\nbehavior rates", "PCA 2 of\nbehavior rates")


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
    for space in (affine, absolute):
        _check_sides(space)
    with plt.rc_context(STYLE):
        fig, axes = figure(COLUMN, HEIGHT, ncols=3)
        for ax, (left, bottom, width, height) in zip(axes, (AFFINE_PANEL, ABSOLUTE_PANEL, CURVE_PANEL), strict=True):
            ax.set_position((left / COLUMN, bottom / HEIGHT, width / COLUMN, height / HEIGHT))
            clean(ax, grid="")
        _draw_affine(axes[0], affine)
        _draw_absolute(axes[1], absolute)
        _legend(fig)
        curves = _draw_curves(axes[2])
        fig.savefig(path)
        plt.close(fig)
    kept = {name: {"share": space["share"].tolist(), "points": dict(zip(space["groups"], space["tips"].tolist())),
                   "bands": [{"threshold": b.threshold, "group": b.group, "behavior": b.behavior, "cut": b.cut, "p": b.p,
                              "shown": {g: b.value(tip) for g, tip in zip(space["groups"], space["tips"])}}
                             for b in space["bands"]]} for name, space in (("affine", affine), ("absolute", absolute))}
    print(json.dumps({**kept, "center": absolute["center"], "curves": curves}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
