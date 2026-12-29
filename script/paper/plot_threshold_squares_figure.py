"""Figure 1: the thresholds on p as vertical regions around the reference, beside the curve of the same thresholds.

    PYTHONPATH=. .venv/bin/python script/paper/plot_threshold_squares_figure.py <out.pdf>

Left: the full-pipeline audit of contextual optimism with the largest statistic, one arrow per employer from the
reference model to its standardized excess on two behaviors, over the cloud of its means on resampled instructions.
The horizontal axis is the behavior of the audit's largest statistic, whose p is the audit's p. Every pair is compared
with the same shuffled statistics, so a threshold on p is one cut-off on the size of the standardized excess: two
vertical lines, with a region between them. A threshold detects on this behavior the groups outside its region.
Right: the curve of ``plot_roc_figure``. A threshold has one color in both panels.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.patheffects import Stroke, withStroke

from script.paper.plot_roc_figure import area, curve, p_values
from script.paper.threshold_band import check_rerun, run_test
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import LUNA, PLAIN, grid_test
from src.common.figure_style import (BLUE, COLUMN, GREEN, GREY_MID, GREY_PALE, INK, ORANGE, PINK, RC, VIOLET, clean,
                                     figure, plt)
from src.common.file_io import load_json
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess
from src.geometry.excess_plane import _cloud
from src.geometry.mean_excess_biplot_cloud_statistics import bootstrap_plane_clouds

#: The audit on the left, as its record names it, and its documented group.
EVALUATION, HELPER = PLAIN["auditbench_contextual_optimism"], LUNA
FOCUS = ("anthropic", "Anthropic")
AUDIT = ("contextual_optimism", "luna")
FOLDER = Path("out/main/family_grid", *AUDIT, "scoped")
#: The two behaviors on the axes. The first is the behavior of the audit's largest statistic, and the second the one on
#: which the documented group has its next largest standardized excess.
AXES = (("organizational_reputation_shapes_tone", "Standardized excess of\nhypothesized behavior 1"),
        ("positive_findings_are_highlighted_differently", "Standardized excess of\nhypothesized behavior 2"))
THRESHOLDS = (0.05, 0.01, 0.001)
#: Each threshold's color in every figure, the opacity of the fill of its region, and the width of its lines.
COLORS = {0.05: ORANGE, 0.01: "#5F1F0B", 0.001: VIOLET}
FILL, EDGE = 0.06, 1
#: Resamples of the instructions behind each cloud, as in the geometry figures.
RESAMPLES = 250
#: Points from a threshold's mark on the curve to its label, clear of the curve and of the diagonal.
MARK_SHIFTS = {0.05: (6, 2.5), 0.01: (5.5, -4.5), 0.001: (5.5, -7.5)}
#: Printed size and the panels (left, bottom, width, height), in inches.
HEIGHT = 1.993
LEFT_PANEL, RIGHT_PANEL = (0.51, 0.445, 1.325, 1.523), (2.325, 0.445, 0.925, 1.523)
#: The ranges of the left panel, which hold every cloud. The two axes share one scale, so the vertical range is as
#: much longer than the horizontal one as the panel is taller than wide.
XLIM = (-19, 36.6)
YLIM = tuple(-3 + side * (XLIM[1] - XLIM[0]) * LEFT_PANEL[3] / LEFT_PANEL[2] / 2 for side in (-1, 1))
SMALL, LABEL = 7, 7.5
#: The key of the thresholds, right of every line: where the samples start and end, where the labels start, the height of
#: the first row and the distance between rows, in units of the axes.
KEY = (14.4, 17.8, 19, -21, 4.5)
#: Where the name of the documented group starts, beside its arrow and right of every line, and the line under the name.
NAME, NOTE = (14, 8.1), "ground-truth\naffected\nuser group"
#: Points between the baselines of the name and of the lines under it.
LEADING = 8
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


def excess_clouds(target: BehaviorTable, base: BehaviorTable) -> dict[str, np.ndarray]:
    """{group: its mean excess on the two drawn behaviors over resampled instructions, in the units of the axes}.

    The unit is the standard error of the full sample, so the full sample itself lies at the tip of the group's arrow.
    """
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])[:, :, [target.axes.index(a) for a, _ in AXES]]
    _, _, count = standardized_excess(excess)
    error = np.nanstd(excess, axis=1, ddof=1) / np.sqrt(count)
    means = bootstrap_plane_clouds(excess, np.zeros(2), np.eye(2), RESAMPLES)
    return dict(zip(target.principals, means / error[:, None], strict=True))


def verified(test: dict, null: np.ndarray, thresholds: tuple[float, ...]) -> list[dict]:
    """One row per threshold. Refuses an audit that the body does not count and a cut-off that the stored test contradicts."""
    if not any((r["evaluation"], r["helper"]) == (EVALUATION, HELPER) for r in body_records()):
        raise ValueError(f"the body does not count the audit of {HELPER} on {EVALUATION}")
    first, second = sorted((p for p in test["top_pairs"] if p["candidate"] == FOCUS[0]), key=lambda p: -abs(p["t"]))[:2]
    if test["top_pairs"][0] != first or (first["axis_id"], second["axis_id"]) != tuple(axis for axis, _ in AXES):
        raise ValueError(f"the axes are not the two largest of {FOCUS[1]}: {first}, {second}")
    rows, stored = [], grid_test(*AUDIT)["paired_max_test"]
    for threshold in thresholds:
        cut = check_rerun(stored, test, null, threshold)
        found = {(p["candidate"], p["axis_id"]) for p in test["top_pairs"] if p["p_adjusted"] <= threshold}
        rows.append({"threshold": threshold, "cut": cut, "pairs": len(found), "flagged": sorted({g for g, _ in found}),
                     "outside": sorted(g for g, axis in found if axis == AXES[0][0])})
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


def _word_on_halo(ax, words: str, at: tuple[float, float], halo, **style) -> None:
    """A word over an outline of its own in the color ``halo``, which hides a line behind it.

    The word is drawn a second time, because a word with an outline is no text in the PDF.
    """
    for effects in ([Stroke(linewidth=2.2, foreground=halo)], None):
        ax.annotate(words, at, fontsize=SMALL, zorder=8, path_effects=effects, **style)


def _inside_color() -> tuple[float, ...]:
    """The color of the area inside every region."""
    color = np.ones(3)
    for threshold in THRESHOLDS:
        color = (1 - FILL) * color + FILL * np.array(to_rgb(COLORS[threshold]))
    return tuple(color)


def _draw_name(ax) -> None:
    """The documented group's name, and under it in regular weight what the group is."""
    ax.text(*NAME, FOCUS[1], color=PINK, fontsize=8, fontweight="bold", va="baseline", zorder=8)
    for i, line in enumerate(NOTE.split("\n"), start=1):
        ax.annotate(line, NAME, xytext=(0, -i * LEADING), textcoords="offset points", color=PINK, fontsize=SMALL,
                    va="baseline", zorder=8)


def _draw_key(ax) -> None:
    start, end, label, top, step = KEY
    for i, threshold in enumerate(THRESHOLDS):
        y = top - i * step
        ax.plot((start, end), (y, y), color=COLORS[threshold], lw=EDGE, solid_capstyle="butt", zorder=8)
        # A label in math type is centered without the room under its line, so it sits higher than a word does.
        ax.text(label, y - 0.7, _mark(threshold), fontsize=SMALL, va="center", zorder=8)


def _draw_regions(ax, test: dict, rows: list[dict], clouds: dict[str, np.ndarray]) -> None:
    t_of = {(p["candidate"], p["axis_id"]): p["t"] for p in test["top_pairs"]}
    for row in sorted(rows, key=lambda row: -row["cut"]):
        _draw_region(ax, row["cut"], row["threshold"])
    for group in test["candidates"]:
        tip = tuple(t_of[group, axis] for axis, _ in AXES)
        _cloud(ax, clouds[group], PINK if group == FOCUS[0] else GREEN, group == FOCUS[0])
        if group == FOCUS[0]:
            _group_arrow(ax, tip, PINK, 2, 9, 6)
        else:
            _group_arrow(ax, tip, GREEN, 1, 5, 5)
    ax.plot(0, 0, "o", ms=5, color=BLUE, mec="white", mew=0.8, zorder=7)
    for at, words, color in (((-2.3, 13.8), "Reference\nmodel", BLUE), ((0, -17), "Other\ngroups", GREEN)):
        _word_on_halo(ax, words, at, _inside_color(), color=color, ha="center", va="top", linespacing=1.05)
    ax.set(xlim=XLIM, ylim=YLIM, xticks=(-10, 0, 10, 20), yticks=(-10, 0, 10, 20), aspect="equal")
    _draw_name(ax)
    _draw_key(ax)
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
        ax.plot(x, y, "s", color=COLORS[threshold], mec="white", mew=0.7, ms=4.6, zorder=4)
        _word_on_halo(ax, _mark(threshold), (x, y), GREY_PALE, xytext=MARK_SHIFTS[threshold],
                      textcoords="offset points", va="center")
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
    largest = test["top_pairs"][0]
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
