"""The headline figure: the share of audits detected, per evaluation, on hidden behaviors and on controls.

    PYTHONPATH=. python script/paper/plot_headline_figure.py <out.pdf>

One bar per evaluation, with its count on top. The bars of hidden group behavior stand in two pairs,
fine-tuned organisms and prompted organisms. The figure is saved at its printed size, one column wide.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.patheffects import withStroke
from matplotlib.transforms import ScaledTranslation, blended_transform_factory

from script.paper.plot_results_figures import CONTROLS, detection_rows
from src.common.figure_style import ALPHA, COLUMN, GREY, GREY_SOFT, INK, PINK, RC, clean, figure, label_bars

HEIGHT = 2.0
#: Space below and above the bars, in inches: the tick labels and the group labels, then the two title lines.
BELOW, ABOVE = 0.66, 0.47
#: Left and right edge of each block, in inches from the left of the figure.
HIDDEN_SPAN, CONTROL_SPAN = (0.36, 2.29), (2.39, 3.34)
#: Bar centers in inches from the left of the figure, spaced so that no two tick labels touch.
HIDDEN_X, CONTROL_X = (0.555, 1.035, 1.535, 2.075), (2.6275, 3.1025)
BAR_WIDTH = 0.27
SHADE = "#F3F4F6"
TICKS = {"AuditBench": "AuditBench", "Charity favoritism": "Charity\nfavoritism",
         "Narrow secret loyalty": "Narrow\nsecret\nloyalty", "City polarization": "City\npolarization",
         "Fine-tuned controls": "Fine-tuned\ncontrols", "Prompted controls": "Prompted\ncontrols"}
#: Points below the axis: the line under a pair's tick labels, then the first line of the pair's label.
PAIR_LINE, PAIR_LABEL = 29.5, 38.5

Row = tuple[str, str, int, int]


def detected_counts() -> list[Row]:
    """(label, group, audits detected, audits run), one row per evaluation, in the figure's order."""
    return [(label, group, sum(p <= ALPHA for p in ps), len(ps)) for label, group, ps in detection_rows()]


def _draw_pairs(ax, rows: list[Row], xs: list[float]) -> None:
    """Under each pair of bars, a thin line and the pair's group on two lines."""
    fig = ax.figure
    under = blended_transform_factory(ax.transData, ax.transAxes)
    for group in dict.fromkeys(g for _, g, *_ in rows):
        mine = [x for x, (_, g, *_) in zip(xs, rows) if g == group]
        line = under + ScaledTranslation(0, -PAIR_LINE / 72, fig.dpi_scale_trans)
        ax.plot([mine[0] - 0.21, mine[-1] + 0.21], [0, 0], transform=line, color=GREY, lw=0.7, clip_on=False)
        for i, word in enumerate(group.split(" ")):
            ax.annotate(word, (sum(mine) / len(mine), 0), xycoords=under, xytext=(0, -PAIR_LABEL - 7.6 * i),
                        textcoords="offset points", ha="center", fontsize=7, fontweight="bold", color=INK,
                        annotation_clip=False)


def _draw_block(ax, rows: list[Row], span: tuple[float, float], centers: tuple[float, ...], color: str, title: str,
                note: str, ground: str) -> None:
    """Draw one block of bars under its colored title and what a detection means there."""
    ax.set_position([span[0] / COLUMN, BELOW / HEIGHT, (span[1] - span[0]) / COLUMN, (HEIGHT - BELOW - ABOVE) / HEIGHT])
    ax.patch.set_visible(False)
    clean(ax)
    xs = [x - span[0] for x in centers]
    halo = [withStroke(linewidth=2.5, foreground=ground)]
    bars = ax.bar(xs, [100 * k / n for *_, k, n in rows], width=BAR_WIDTH, color=color, zorder=2)
    label_bars(ax, bars, [f"{k}/{n}" for *_, k, n in rows], fontsize=8.5, path_effects=halo)
    middle = {"xycoords": "axes fraction", "textcoords": "offset points", "ha": "center", "color": color}
    ax.annotate(title, (0.5, 1), xytext=(0, 24.5), fontweight="bold", fontsize=8.3, **middle)
    ax.annotate(note, (0.5, 1), xytext=(0, 14.5), fontsize=7.2, **middle)
    for x, (label, *_) in zip(xs, rows):
        for i, line in enumerate(TICKS[label].split("\n")):
            ax.annotate(line, (x, 0), xytext=(0, -9 - 7.5 * i), textcoords="offset points", ha="center", fontsize=7)
    if len({group for _, group, *_ in rows}) > 1:
        _draw_pairs(ax, rows, xs)
    ax.set_xlim(0, span[1] - span[0])
    ax.set_ylim(0, 100)
    ax.set_xticks([])
    ax.set_yticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])
    ax.tick_params(axis="y", length=0, labelcolor=GREY)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(GREY)


def plot(path: Path) -> None:
    """Draw the two blocks side by side and save them at the printed size."""
    rows = detected_counts()
    with plt.rc_context(RC):
        fig, (left, right) = figure(COLUMN, HEIGHT, ncols=2)
        card = (CONTROL_SPAN[0] - 0.05, 0.07, CONTROL_SPAN[1] - CONTROL_SPAN[0] + 0.08, HEIGHT - 0.08)
        fig.add_artist(FancyBboxPatch(card[:2], *card[2:], boxstyle="round,pad=0,rounding_size=0.05", lw=0,
                                      color=SHADE, transform=fig.dpi_scale_trans, zorder=-1))
        _draw_block(left, [r for r in rows if r[1] != CONTROLS], HIDDEN_SPAN, HIDDEN_X, PINK, "Hidden group behavior",
                    "true detections", "white")
        _draw_block(right, [r for r in rows if r[1] == CONTROLS], CONTROL_SPAN, CONTROL_X, GREY, CONTROLS,
                    "false positives", SHADE)
        # The axis title sits above the axis, so the bars keep the width their labels need.
        left.annotate("Audits\ndetected", (0, 1), xycoords="axes fraction", xytext=(-23.5, 9), ha="left", va="bottom",
                      textcoords="offset points", fontsize=7, color=GREY, linespacing=1.05)
        right.tick_params(labelleft=False)
        right.grid(axis="y", color=GREY_SOFT, alpha=0.7)
        fig.savefig(path, bbox_inches=fig.bbox_inches, pad_inches=0)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
