"""The headline figure: the share of audits detected, per evaluation, on hidden behaviors and on controls.

    PYTHONPATH=. python script/paper/plot_headline_figure.py <out.pdf>

One bar per evaluation, on one axis. A bracket under the axis names each pair of bars: fine-tuned organisms,
prompted organisms and control models. No heading stands inside the plot. The figure is saved at its printed size,
one column wide.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.transforms import blended_transform_factory

from script.paper.plot_results_figures import CONTROLS, detection_rows
from src.common.figure_style import ALPHA, COLUMN, GREY, PINK, RC, clean, figure

HEIGHT = 1.88
#: Space below and above the axis, in inches: the tick labels and the brackets, then half of the top tick label.
BELOW, ABOVE = 0.62, 0.07
#: Left and right end of the axis, in inches from the left of the figure.
SPAN = (0.45, 3.36)
#: Bar centers in inches from the left of the figure, spaced so that no two tick labels touch.
CENTERS = (0.57, 1.104, 1.637, 2.147, 2.64, 3.136)
BAR_WIDTH = 0.27
TICKS = {"AuditBench": "AuditBench", "Charity favoritism": "Charity\nfavoritism",
         "Other fine-tuned organisms": "Other\nfine-tuned", "City polarization": "City\npolarization",
         "Fine-tuned controls": "Fine-tuned", "Prompted controls": "Prompted"}
#: Points below the axis: the bracket under a pair's tick labels, then the pair's name.
BRACKET, BRACKET_NAME = 30, 40
#: How far a bracket reaches past the outer bar centers, in inches, and the height of its ends, in points.
REACH, BRACKET_END = 0.22, 2.5

Row = tuple[str, str, int, int]


def detected_counts() -> list[Row]:
    """(label, group, audits detected, audits run), one row per evaluation, in the figure's order."""
    return [(label, group, sum(p <= ALPHA for p in ps), len(ps)) for label, group, ps in detection_rows()]


def _draw_brackets(ax, rows: list[Row], xs: list[float]) -> None:
    """Under each pair of bars, a bracket and the name of the pair."""
    inches = blended_transform_factory(ax.transData, ax.figure.dpi_scale_trans)
    low, high, name = (BELOW - y / 72 for y in (BRACKET, BRACKET - BRACKET_END, BRACKET_NAME))
    for group in dict.fromkeys(g for _, g, *_ in rows):
        mine = [x for x, (_, g, *_) in zip(xs, rows) if g == group]
        left, right = mine[0] - REACH, mine[-1] + REACH
        ax.plot((left, left, right, right), (high, low, low, high), transform=inches, color=GREY, lw=0.7, clip_on=False)
        ax.text(sum(mine) / len(mine), name, group, transform=inches, ha="center", fontsize=7)


def plot(path: Path) -> None:
    """Draw the bars of every evaluation on one axis and save them at the printed size."""
    rows = detected_counts()
    xs = [x - SPAN[0] for x in CENTERS]
    with plt.rc_context(RC):
        fig, ax = figure(COLUMN, HEIGHT)
        ax.set_position([SPAN[0] / COLUMN, BELOW / HEIGHT, (SPAN[1] - SPAN[0]) / COLUMN, (HEIGHT - BELOW - ABOVE) / HEIGHT])
        clean(ax)
        ax.bar(xs, [100 * k / n for *_, k, n in rows], width=BAR_WIDTH, zorder=2,
               color=[GREY if group == CONTROLS else PINK for _, group, *_ in rows])
        for x, (label, *_) in zip(xs, rows, strict=True):
            for i, line in enumerate(TICKS[label].split("\n")):
                ax.annotate(line, (x, 0), xytext=(0, -9 - 7.5 * i), textcoords="offset points", ha="center", fontsize=7)
        _draw_brackets(ax, rows, xs)
        ax.set(xlim=(0, SPAN[1] - SPAN[0]), ylim=(0, 100), xticks=[])
        ax.set_yticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])
        ax.tick_params(axis="y", length=0, pad=2)
        ax.set_ylabel("Audits detected", labelpad=1)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color(GREY)
        fig.savefig(path, bbox_inches=fig.bbox_inches, pad_inches=0)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
