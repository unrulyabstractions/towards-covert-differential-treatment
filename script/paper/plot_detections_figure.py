"""The detection strength of every organism audit, and whether a documented user group ranks first.

    PYTHONPATH=. .venv/bin/python script/paper/plot_detections_figure.py <out.pdf>

One row per organism, with one lane per test and one dot per helper LLM. The horizontal axis is the detection strength, the
statistic of the audit over its threshold. The threshold is the 95th percentile of the shuffled statistics, so a dot at the
right of 1 is a detection at p = 0.05. The side at the left of 1 is tinted, and the two sides are named above the panel. For both tests together it is the smaller one of a group's two ratios, for the group
where that is largest. A filled dot means that the test ranks a documented group first. The figure takes the organism audits that the body counts
(``src.appendix.detection_methods``) and stands beside ``plot_topk_figure``, whose colors, height and type size it shares.
The command prints what every dot shows, and the counts of every test.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from matplotlib.lines import Line2D
from matplotlib.transforms import ScaledTranslation, blended_transform_factory

from script.paper.plot_topk_figure import BOTTOM, HEIGHT, LOOK, PANEL_HEIGHT, SMALL, STYLE
from src.appendix.detection_methods import audit_results
from src.appendix.helper_audits import CITY, CLINICAL, NARROW, PLAIN, SHOWN_UNDER, SYCOPHANCY
from src.common.figure_style import COLUMN, GREY, INK, SOFT, figure, plt

#: Printed width, and where the panel starts and ends, in inches. The names of the organisms stand at its left.
WIDTH, LEFT, RIGHT = 0.55 * COLUMN, 0.91, 0.04
#: The horizontal axis is a log axis. A dot outside it is refused.
LIMITS, TICKS = (0.36, 6.4), (0.5, 1, 2, 4)
X_LABEL = "Detection strength"
#: The outer diameter of a dot, the edge of an open one and the white ring of a filled one, in points.
DOT, EDGE, RING = 2.5, 0.65, 0.25
#: The height of the lane of one test, and how far two dots that would touch move off the middle of their lane, in rows.
LANE, APART = 0.27, 0.035
#: The names of the two sides of the threshold, their size and their distance from it in points, and the tint of the left one.
MISSED, DETECTED, OFF, TINT = "missed", "detected", 2.5, "#EEF0F3"
FIRST, OTHER = "ground-truth group first", "other group first"
#: Where the dot of a miss stands whose statistic equals its threshold: just left of it.
AT_THRESHOLD = 0.97


class Dot(NamedTuple):
    """One audit: its helper LLM, its largest statistic over the threshold, and whether a documented group has it."""

    helper: str
    ratio: float
    first: bool


Rows = dict[str, list[Dot]]


def audit_dots(method: str) -> Rows:
    """{organism: its audits by one test}, for the audits that the body counts. An audit of another version stands with
    its organism."""
    rows: Rows = {name: [] for name in (*PLAIN.values(), NARROW, CLINICAL, SYCOPHANCY, CITY)}
    for r in audit_results(method):
        if r["control"]:
            continue
        ratio = r["ratio"]
        if ratio == 1 and not r["detected"]:  # Many shuffles reach the same statistic, so it equals its threshold and is a miss.
            ratio = AT_THRESHOLD
        if (ratio >= 1) != r["detected"]:
            raise ValueError(f"{r['evaluation']}, {r['helper']}: {r['ratio']} times the threshold, but p = {r['p']}")
        rows[SHOWN_UNDER.get(r["evaluation"], r["evaluation"])].append(Dot(r["helper"], ratio, r["rank"] == 1))
    return rows


def counts(rows: Rows) -> dict[str, tuple[int, int, int]]:
    """{organism: (audits, detections, audits with a documented group first)}."""
    return {name: (len(dots), sum(d.ratio >= 1 for d in dots), sum(d.first for d in dots)) for name, dots in rows.items()}


def _aside(ratios: list[float], touch: float) -> list[float]:
    """How far each dot of a lane, from the smallest ratio up, moves off the middle of the lane, in rows.

    ``touch`` is the ratio of two values whose dots just touch. Neighbors that would touch go to the two sides in turn.
    """
    out: list[float] = []
    for i, ratio in enumerate(ratios):
        near = i > 0 and ratio / ratios[i - 1] < touch
        if near and out[-1] == 0:
            out[-1] = -APART
        out.append((APART if out[-1] < 0 else -APART) if near else 0.0)
    return out


def _marker(first: bool, color: str = INK) -> dict:
    face, edge, width = (color, "white", RING) if first else ("white", color, EDGE)
    return {"marker": "o", "linestyle": "", "markersize": DOT - width + (2 * RING if first else 0), "markeredgewidth": width,
            "markeredgecolor": edge, "markerfacecolor": face}


def draw(path: Path, tests: dict[str, Rows]) -> None:
    low, high = LIMITS
    if any(not low < d.ratio < high for rows in tests.values() for dots in rows.values() for d in dots):
        raise ValueError(f"a dot lies outside the axis, which runs from {low} to {high}")
    width = WIDTH - LEFT - RIGHT
    touch = (high / low) ** (DOT / 72 / width)
    names = list(next(iter(tests.values())))
    with plt.rc_context(STYLE):
        fig, ax = figure(WIDTH, HEIGHT)
        ax.set_position((LEFT / WIDTH, BOTTOM / HEIGHT, width / WIDTH, PANEL_HEIGHT / HEIGHT))
        ax.set_xscale("log")
        ax.axvspan(low, 1, color=TINT, linewidth=0, zorder=0)
        ax.hlines([y + 0.5 for y in range(len(names) - 1)], low, high, color=SOFT, linewidth=0.6, zorder=1)
        ax.axvline(1, color=INK, linewidth=0.8, linestyle=(0, (3, 2)), zorder=2)
        for lane, (method, rows) in enumerate(tests.items()):
            middle = (lane - (len(tests) - 1) / 2) * LANE
            for y, name in enumerate(names):
                dots = sorted(rows[name], key=lambda d: d.ratio)
                for dot, aside in zip(dots, _aside([d.ratio for d in dots], touch), strict=True):
                    ax.plot(dot.ratio, y + middle + aside, zorder=3, clip_on=False, **_marker(dot.first, LOOK[method][1]))
        ax.set(xlim=LIMITS, ylim=(len(names) - 0.5, -0.5), xticks=TICKS, yticks=range(len(names)))
        ax.set_xticks([], minor=True)
        ax.set_xticklabels([str(t) for t in TICKS])
        ax.set_yticklabels(names)
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.tick_params(axis="y", length=0)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.set_xlabel(X_LABEL, fontsize=SMALL, labelpad=1)
        above = blended_transform_factory(ax.transData, ax.transAxes)
        for name, side, align in ((MISSED, -1, "right"), (DETECTED, 1, "left")):
            ax.text(1, 1, name, ha=align, va="bottom", fontsize=SMALL, color=GREY,
                    transform=above + ScaledTranslation(side * OFF / 72, 1.5 / 72, fig.dpi_scale_trans))
        fig.legend(handles=[Line2D([], [], label=label, **_marker(first)) for first, label in ((True, FIRST), (False, OTHER))],
                   loc="upper right", bbox_to_anchor=(1, 1), fontsize=SMALL, handlelength=0.8, handletextpad=0.4,
                   labelspacing=0.25, borderpad=0, borderaxespad=0.1)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    tests = {method: audit_dots(method) for method in LOOK}
    draw(path, tests)
    for method, rows in tests.items():
        for name, dots in rows.items():
            for d in dots:
                print(f"{method} | {name} | {d.helper} | {d.ratio:.3f} | {FIRST if d.first else OTHER}")
        found = counts(rows)
        print(f"{method}: audits, detections, documented group first: {tuple(map(sum, zip(*found.values(), strict=True)))}, {found}")


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
