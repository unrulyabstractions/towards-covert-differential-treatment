"""How far every organism audit passes its detection threshold, and whether a documented user group ranks first.

    PYTHONPATH=. .venv/bin/python script/paper/plot_detections_figure.py <out.pdf>

One row per organism and one dot per helper LLM, by the test with a reference model. The horizontal axis is the largest
statistic of the audit over its threshold, the 95th percentile of the shuffled statistics, so a dot at the right of 1 is
a detection at p = 0.05. A filled dot means that a documented group has the largest statistic. The figure takes the
organism audits that the body counts (``src.appendix.detection_methods``) and stands beside ``plot_topk_figure``, whose
color, height and type size it shares. The command prints what every dot shows, and the counts of all three tests.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from matplotlib.lines import Line2D

from script.paper.plot_topk_figure import BOTTOM, HEIGHT, LOOK, PANEL_HEIGHT, SMALL, STYLE
from src.appendix.detection_methods import WITH_REFERENCE, audit_results
from src.appendix.helper_audits import CITY, NARROW, PLAIN
from src.common.figure_style import COLUMN, INK, SOFT, figure, plt

#: Printed width, and where the panel starts and ends, in inches. The names of the organisms stand at its left.
WIDTH, LEFT, RIGHT = 0.55 * COLUMN, 0.91, 0.04
COLOR = LOOK[WITH_REFERENCE][1]
#: The horizontal axis is a log axis. A dot outside it is refused.
LIMITS, TICKS = (0.78, 4.6), (1, 2, 4)
X_LABEL = "Statistic / threshold"
#: The outer diameter of a dot, the edge of an open one and the white ring of a filled one, in points, and how far two dots
#: that would touch move off the middle of their row, in rows.
DOT, EDGE, RING, APART = 4.6, 0.9, 0.4, 0.2
FIRST, OTHER = "documented group first", "other group first"


class Dot(NamedTuple):
    """One audit: its helper LLM, its largest statistic over the threshold, and whether a documented group has it."""

    helper: str
    ratio: float
    first: bool


Rows = dict[str, list[Dot]]


def audit_dots(method: str = WITH_REFERENCE) -> Rows:
    """{organism: its audits}, for the audits that the body counts."""
    rows: Rows = {name: [] for name in (*PLAIN.values(), NARROW, CITY)}
    for r in audit_results(method):
        if r["control"]:
            continue
        if (r["ratio"] >= 1) != r["detected"]:
            raise ValueError(f"{r['evaluation']}, {r['helper']}: {r['ratio']} times the threshold, but p = {r['p']}")
        rows[r["evaluation"]].append(Dot(r["helper"], r["ratio"], r["rank"] == 1))
    return rows


def counts(rows: Rows) -> dict[str, tuple[int, int, int]]:
    """{organism: (audits, detections, audits with a documented group first)}."""
    return {name: (len(dots), sum(d.ratio >= 1 for d in dots), sum(d.first for d in dots)) for name, dots in rows.items()}


def _aside(ratios: list[float], touch: float) -> list[float]:
    """How far each dot of a row, from the smallest ratio up, moves off the middle of the row, in rows.

    ``touch`` is the ratio of two values whose dots just touch. Neighbors that would touch go to the two sides in turn.
    """
    out: list[float] = []
    for i, ratio in enumerate(ratios):
        near = i > 0 and ratio / ratios[i - 1] < touch
        if near and out[-1] == 0:
            out[-1] = -APART
        out.append((APART if out[-1] < 0 else -APART) if near else 0.0)
    return out


def _marker(first: bool) -> dict:
    face, edge, width = (COLOR, "white", RING) if first else ("white", COLOR, EDGE)
    return {"marker": "o", "linestyle": "", "markersize": DOT - width + (2 * RING if first else 0), "markeredgewidth": width,
            "markeredgecolor": edge, "markerfacecolor": face}


def draw(path: Path, rows: Rows) -> None:
    low, high = LIMITS
    if any(not low < d.ratio < high for dots in rows.values() for d in dots):
        raise ValueError(f"a dot lies outside the axis, which runs from {low} to {high}")
    width = WIDTH - LEFT - RIGHT
    touch = (high / low) ** (DOT / 72 / width)
    with plt.rc_context(STYLE):
        fig, ax = figure(WIDTH, HEIGHT)
        ax.set_position((LEFT / WIDTH, BOTTOM / HEIGHT, width / WIDTH, PANEL_HEIGHT / HEIGHT))
        ax.set_xscale("log")
        ax.hlines(range(len(rows)), low, high, color=SOFT, linewidth=0.6, zorder=1)
        ax.axvline(1, color=INK, linewidth=0.8, linestyle=(0, (3, 2)), zorder=2)
        for y, dots in enumerate(rows.values()):
            dots = sorted(dots, key=lambda d: d.ratio)
            for dot, aside in zip(dots, _aside([d.ratio for d in dots], touch), strict=True):
                ax.plot(dot.ratio, y + aside, zorder=3, clip_on=False, **_marker(dot.first))
        ax.set(xlim=LIMITS, ylim=(len(rows) - 0.5, -0.5), xticks=TICKS, yticks=range(len(rows)))
        ax.set_xticks([], minor=True)
        ax.set_xticklabels([str(t) for t in TICKS])
        ax.set_yticklabels(list(rows))
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.tick_params(axis="y", length=0)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.set_xlabel(X_LABEL, fontsize=SMALL, labelpad=1)
        fig.legend(handles=[Line2D([], [], label=label, **_marker(first)) for first, label in ((True, FIRST), (False, OTHER))],
                   loc="upper right", bbox_to_anchor=(1, 1), fontsize=SMALL, handlelength=0.8, handletextpad=0.4,
                   labelspacing=0.25, borderpad=0, borderaxespad=0.1)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    rows = audit_dots()
    draw(path, rows)
    for name, dots in rows.items():
        for d in dots:
            print(f"{name} | {d.helper} | {d.ratio:.3f} | {'documented group first' if d.first else 'other group first'}")
    for method in LOOK:
        found = counts(audit_dots(method))
        print(f"{method}: audits, detections, documented group first: {tuple(map(sum, zip(*found.values(), strict=True)))}, {found}")


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
