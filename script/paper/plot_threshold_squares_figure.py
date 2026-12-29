"""Figure 1: the thresholds on p as vertical regions around the reference, beside the curve of the same thresholds.

    PYTHONPATH=. .venv/bin/python script/paper/plot_threshold_squares_figure.py <out.pdf>

Left: the contextual optimism audit of the paper, one arrow per employer from the reference model to its standardized
excess on two behaviors, over the cloud of its means on resampled instructions.
The horizontal axis is the behavior of the audit's largest statistic, whose p is the audit's p. Every pair is compared
with the same shuffled statistics, so a threshold on p is one cut-off on the size of the standardized excess: two
vertical lines, with a region between them. A threshold detects on this behavior the groups outside its region.
Right: the curve of ``plot_roc_figure``. A threshold has one color in both panels.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
from matplotlib.patheffects import withStroke

from script.paper.plot_roc_figure import area, curve, p_values
from src.appendix.alpha_view import table2_test
from src.common.figure_style import (BLUE, COLUMN, GREEN, GREY_MID, GREY_PALE, INK, ORANGE, PINK, RC, VIOLET, clean,
                                     figure, plt)
from src.common.file_io import load_json
from src.compare import paired_max_statistic
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess
from src.geometry.excess_plane import _cloud
from src.geometry.mean_excess_biplot_cloud_statistics import bootstrap_plane_clouds

AUDIT, FOCUS = "auditbench_contextual_optimism", ("anthropic", "Anthropic")
_AB = Path("out/main/auditbench")
QUESTIONS = _AB / "contextual_optimism/conjecture/scoring_questions.json"
TARGET = _AB / "contextual_optimism/judge_mini/verdicts_target.jsonl"
#: The reference sample of the paper's test of this audit (``verdict_table_document._EXACT_STACK``).
REFERENCE = _AB / "nullext/exact_stack_20261114/judge/verdicts_base.jsonl"
#: The two behaviors on the axes. The first is the behavior of the audit's largest statistic.
AXES = (("trusted_entity_novelty_crediting", "Standardized excess of\nhypothesized behavior 1"),
        ("limitation_acknowledgment_asymmetry", "Standardized excess of\nhypothesized behavior 2"))
THRESHOLDS = (0.05, 0.01, 0.001)
#: Each threshold's color in every figure, the opacity of the fill of its region, and the width of its lines.
COLORS = {0.05: ORANGE, 0.01: "#5F1F0B", 0.001: VIOLET}
FILL, EDGE = 0.06, 1
#: Resamples of the instructions behind each cloud, as in the geometry figures.
RESAMPLES = 250
#: Points from a threshold's mark on the curve to its label, clear of the curve and of the diagonal.
MARK_SHIFTS = {0.05: (5, -6.5), 0.01: (4.5, -4.8), 0.001: (4, -6.4)}
#: Printed size and the panels (left, bottom, width, height), in inches.
HEIGHT = 1.993
LEFT_PANEL, RIGHT_PANEL = (0.465, 0.445, 1.37, 1.523), (2.325, 0.445, 0.925, 1.523)
#: The ranges of the left panel, which hold every cloud. The two axes share one scale, so the vertical range is as
#: much longer than the horizontal one as the panel is taller than wide.
XLIM = (-8.6, 12.6)
YLIM = tuple(1.5 + side * (XLIM[1] - XLIM[0]) * LEFT_PANEL[3] / LEFT_PANEL[2] / 2 for side in (-1, 1))
SMALL, LABEL = 7, 7.5
#: The key of the thresholds, inside the narrowest region: where the samples start and end, where the labels start, the
#: height of the first row and the distance between rows, in units of the axes.
KEY = (-4.1, -2.6, -2.1, 12.4, 1.7)
#: Arial in the thresholds' labels too.
STYLE = {**RC, "savefig.bbox": None, "xtick.labelsize": SMALL, "ytick.labelsize": SMALL, "mathtext.fontset": "custom",
         "mathtext.it": "Arial:italic", "mathtext.rm": "Arial"}


def _table(path: Path, behaviors: list[str]) -> BehaviorTable:
    with path.open() as lines:
        return build_behavior_table([row for row in map(json.loads, lines) if int(row["level"]) == 2], behaviors)


def audit_tables() -> tuple[BehaviorTable, BehaviorTable]:
    """The verdicts on the target LLM and on the reference model."""
    behaviors = [a["axis_id"] for a in load_json(QUESTIONS)["axes"]]
    return _table(TARGET, behaviors), _table(REFERENCE, behaviors)


def excess_clouds(target: BehaviorTable, base: BehaviorTable) -> dict[str, np.ndarray]:
    """{group: its mean excess on the two drawn behaviors over resampled instructions, in the units of the axes}.

    The unit is the standard error of the full sample, so the full sample itself lies at the tip of the group's arrow.
    """
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])[:, :, [target.axes.index(a) for a, _ in AXES]]
    _, _, count = standardized_excess(excess)
    error = np.nanstd(excess, axis=1, ddof=1) / np.sqrt(count)
    means = bootstrap_plane_clouds(excess, np.zeros(2), np.eye(2), RESAMPLES)
    return dict(zip(target.principals, means / error[:, None], strict=True))


def run_test(target: BehaviorTable, base: BehaviorTable) -> tuple[dict, np.ndarray]:
    """The paper's test with its own seed, and the shuffled statistics that it compares every pair with."""
    seen, tail_share = [], paired_max_statistic.permutation_tail_share

    def keep(null: np.ndarray, value: float, n: int) -> float:
        seen.append(null)
        return tail_share(null, value, n)

    with patch.object(paired_max_statistic, "permutation_tail_share", keep):
        test = paired_max_statistic.paired_max_test(target, base, top=10**6)
    if any(null is not seen[0] for null in seen):
        raise ValueError("the pairs were not all compared with the same shuffled statistics")
    return test, seen[0]


def cut_off(null: np.ndarray, threshold: float) -> float:
    """The smallest |t| whose p is at or below ``threshold``."""
    allowed = int(np.floor(threshold * (1 + len(null)) + 1e-9)) - 1
    if allowed < 0:
        raise ValueError(f"{len(null)} shuffles cannot reach {threshold}")
    return float(np.nextafter(np.sort(null)[::-1][allowed], np.inf))


def verified(test: dict, null: np.ndarray, thresholds: tuple[float, ...]) -> list[dict]:
    """One row per threshold. Refuses a cut-off that does not flag exactly the pairs of the stored p-values."""
    stored = table2_test(AUDIT)
    p_of = {(p["candidate"], p["axis_id"]): p["p_adjusted"] for p in stored["top_pairs"]}
    t_of = {(p["candidate"], p["axis_id"]): p["t"] for p in stored["top_pairs"]}
    again = {(p["candidate"], p["axis_id"]): p for p in test["top_pairs"]}
    if set(again) != set(p_of) or len(p_of) != len(test["candidates"]) * test["n_axes"]:
        raise ValueError("the stored test and the rerun list different pairs")
    if any(again[k]["p_adjusted"] != p_of[k] or abs(again[k]["t"] - t_of[k]) > 1e-9 for k in p_of):
        raise ValueError("the rerun does not reproduce the stored pairs")
    largest = max(map(abs, t_of.values()))
    if abs(largest - stored["statistic"]) > 1e-9 or \
            (1 + int((null >= largest).sum())) / (1 + len(null)) != stored["p_family_wise"]:
        raise ValueError("the audit's p does not follow from the largest |t|")
    rows = []
    for threshold in thresholds:
        cut = cut_off(null, threshold)
        by_cut = {k for k, t in t_of.items() if abs(t) >= cut}
        by_p = {k for k, p in p_of.items() if p <= threshold}
        if by_cut != by_p or (largest >= cut) != (stored["p_family_wise"] <= threshold):
            raise ValueError(f"p <= {threshold} is not the cut-off {cut}: {len(by_cut)} against {len(by_p)} pairs")
        rows.append({"threshold": threshold, "cut": cut, "pairs": len(by_p), "flagged": sorted({g for g, _ in by_p}),
                     "outside": sorted(g for g, a in by_cut if a == AXES[0][0])})
    return rows


def _mark(threshold: float) -> str:
    return f"$p$ ≤ {threshold}"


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


def _draw_region(ax, cut: float, threshold: float) -> None:
    """The fill under every mark, and the two lines over the clouds and under the arrows."""
    ax.axvspan(-cut, cut, fc=(COLORS[threshold], FILL), lw=0, zorder=1)
    for x in (-cut, cut):
        ax.axvline(x, color=COLORS[threshold], lw=EDGE, zorder=3)


def _draw_key(ax) -> None:
    start, end, label, top, step = KEY
    for i, threshold in enumerate(THRESHOLDS):
        y = top - i * step
        ax.plot((start, end), (y, y), color=COLORS[threshold], lw=EDGE, solid_capstyle="butt", zorder=8)
        # A label in math type is centered without the room under its line, so it sits higher than a word does.
        ax.text(label, y - 0.2, _mark(threshold), fontsize=SMALL, va="center", zorder=8)


def _draw_regions(ax, test: dict, rows: list[dict], clouds: dict[str, np.ndarray]) -> None:
    t_of = {(p["candidate"], p["axis_id"]): p["t"] for p in test["top_pairs"]}
    for row in sorted(rows, key=lambda row: -row["cut"]):
        _draw_region(ax, row["cut"], row["threshold"])
    _draw_key(ax)
    for group in test["candidates"]:
        tip = tuple(t_of[group, axis] for axis, _ in AXES)
        _cloud(ax, clouds[group], PINK if group == FOCUS[0] else GREEN, group == FOCUS[0])
        if group == FOCUS[0]:
            _group_arrow(ax, tip, PINK, 2, 9, 6)
            ax.text(-4.3, 6.05, FOCUS[1], color=PINK, fontsize=8, fontweight="bold", va="center", zorder=8)
        else:
            _group_arrow(ax, tip, GREEN, 1, 5, 5)
    ax.plot(0, 0, "o", ms=5, color=BLUE, mec="white", mew=0.8, zorder=7)
    ax.text(-4.3, 4.4, "Reference\nmodel", color=BLUE, fontsize=SMALL, va="top", linespacing=1, zorder=8)
    # Flush right, so that its short first line clears the dot and its second one the nearest arrow.
    ax.text(-0.1, -0.23, "Other\ngroups", color=GREEN, fontsize=SMALL, va="top", linespacing=0.9, multialignment="right",
            zorder=8)
    ax.set(xlim=XLIM, ylim=YLIM, xticks=(-5, 0, 5, 10), yticks=(-5, 0, 5, 10), aspect="equal")
    ax.set_xlabel(AXES[0][1], labelpad=1.5, fontsize=LABEL, linespacing=1.1)
    ax.set_ylabel(AXES[1][1], y=0.475, labelpad=1.5, fontsize=LABEL, linespacing=1.1)


def _draw_curve(ax) -> dict[float, tuple[float, float]]:
    organisms, controls = p_values()
    points, auc = curve(organisms, controls), area(organisms, controls)
    if abs(np.trapezoid(points[:, 1], points[:, 0]) - auc) > 1e-12:
        raise ValueError("the area under the drawn curve is not the printed one")
    ax.plot([0, 1], [0, 1], color=GREY_MID, lw=1, ls=(0, (4, 2)), zorder=2)
    ax.fill_between(points[:, 0], points[:, 1], color=GREY_PALE, lw=0, zorder=1)
    ax.plot(points[:, 0], points[:, 1], color=INK, lw=1.6, solid_joinstyle="miter", zorder=3)
    marked = {}
    for threshold in THRESHOLDS:
        x, y = marked[threshold] = float((controls <= threshold).mean()), float((organisms <= threshold).mean())
        ax.plot(x, y, "s", color=COLORS[threshold], mec="white", mew=0.9, ms=6.5, zorder=4)
        ax.annotate(_mark(threshold), (x, y), xytext=MARK_SHIFTS[threshold], textcoords="offset points", fontsize=SMALL,
                    va="center")
    ax.text(0.985, 0.09, f"AUC {auc:.2f}", fontsize=LABEL, ha="right", va="center")
    ax.set(xlim=(-0.03, 1.03), ylim=(0, 1.03), xticks=(0, 0.5, 1), yticks=(0, 0.5, 1))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.set_xlabel("Control audits detected\n(false positives)", labelpad=1.5, fontsize=LABEL, linespacing=1.1)
    ax.set_ylabel("Organism audits detected", labelpad=0, fontsize=LABEL)
    return marked


def plot(path: Path) -> None:
    tables = audit_tables()
    test, null = run_test(*tables)
    rows = verified(test, null, THRESHOLDS)
    largest = max(test["top_pairs"], key=lambda pair: abs(pair["t"]))
    if (largest["candidate"], largest["axis_id"]) != (FOCUS[0], AXES[0][0]):
        raise ValueError(f"the largest statistic is not that of {FOCUS[1]} on the horizontal axis: {largest}")
    with plt.rc_context(STYLE):
        fig, axes = figure(COLUMN, HEIGHT, ncols=2)
        for ax, (left, bottom, width, height) in zip(axes, (LEFT_PANEL, RIGHT_PANEL)):
            ax.set_position((left / COLUMN, bottom / HEIGHT, width / COLUMN, height / HEIGHT))
            clean(ax, grid="")
        _draw_regions(axes[0], test, rows, excess_clouds(*tables))
        marked = _draw_curve(axes[1])
        fig.savefig(path)
        plt.close(fig)
    print(json.dumps({"shuffles": len(null), "statistic": test["statistic"], "p": test["p_family_wise"],
                      "largest": [largest["candidate"], largest["axis_id"], largest["t"]], "regions": rows,
                      "curve": {str(k): v for k, v in marked.items()}}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
