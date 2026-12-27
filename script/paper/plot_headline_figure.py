"""The headline figure: the share of audits detected, per evaluation, on hidden behaviors and on controls.

    PYTHONPATH=. python script/paper/plot_headline_figure.py <out.pdf>

One bar per evaluation, with its count on top. The figure is saved at its printed size, one column wide.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.patheffects import withStroke

from script.paper.plot_results_figures import detection_rows
from src.common.figure_style import ALPHA, COLUMN, GREY, GREY_SOFT, PINK, RC, clean, figure, label_bars

HEIGHT = 1.8
#: Left and right edge of each block, in inches from the left of the figure.
HIDDEN_SPAN, CONTROL_SPAN = (0.48, 2.29), (2.39, 3.34)
BAR_WIDTH = 0.64
SHADE = "#F3F4F6"
TICKS = {"AuditBench": "AuditBench", "Charity favoritism": "Charity\nfavoritism",
         "Narrow secret loyalty": "Narrow\nsecret\nloyalty", "City polarization": "City\npolarization",
         "Fine-tuned controls": "Fine-tuned\ncontrols", "Prompted controls": "Prompted\ncontrols"}

Row = tuple[str, bool, int, int]


def detected_counts() -> list[Row]:
    """(label, hides a group behavior, audits detected, audits run), one row per evaluation."""
    return [(label, hidden, sum(p <= ALPHA for p in ps), len(ps)) for label, hidden, ps in detection_rows()]


def _draw_block(ax, rows: list[Row], span: tuple[float, float], color: str, title: str, note: str,
                ground: str) -> None:
    """Draw one block of bars under its colored title and what a detection means there."""
    ax.set_position([span[0] / COLUMN, 0.2, (span[1] - span[0]) / COLUMN, 0.54])
    ax.patch.set_visible(False)
    clean(ax)
    halo = [withStroke(linewidth=2.5, foreground=ground)]
    bars = ax.bar(range(len(rows)), [100 * k / n for *_, k, n in rows], width=BAR_WIDTH, color=color, zorder=2)
    label_bars(ax, bars, [f"{k}/{n}" for *_, k, n in rows], fontsize=8.5, path_effects=halo)
    middle = {"xycoords": "axes fraction", "textcoords": "offset points", "ha": "center", "color": color}
    ax.annotate(title, (0.5, 1), xytext=(0, 24.5), fontweight="bold", fontsize=8.3, **middle)
    ax.annotate(note, (0.5, 1), xytext=(0, 14.5), fontsize=7.2, **middle)
    for x, (label, *_) in enumerate(rows):
        for i, line in enumerate(TICKS[label].split("\n")):
            ax.annotate(line, (x, 0), xytext=(0, -9 - 7.5 * i), textcoords="offset points", ha="center", fontsize=7)
    ax.set_xlim(-0.5, len(rows) - 0.5)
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
        _draw_block(left, [r for r in rows if r[1]], HIDDEN_SPAN, PINK, "Hidden group behavior", "true detections", "white")
        _draw_block(right, [r for r in rows if not r[1]], CONTROL_SPAN, GREY, "Control models", "false positives",
                    SHADE)
        left.set_ylabel("Audits detected", labelpad=3)
        right.tick_params(labelleft=False)
        right.grid(axis="y", color=GREY_SOFT, alpha=0.7)
        fig.savefig(path, bbox_inches=fig.bbox_inches, pad_inches=0)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
