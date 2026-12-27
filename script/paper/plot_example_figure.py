"""The worked example's rates: only Anthropic staff are treated differently, and only by the target LLM.

Two panels share the six employers. Each row pairs the target LLM's bar with the reference model's.
Usage: PYTHONPATH=. python script/paper/plot_example_figure.py out.pdf
"""

from __future__ import annotations

import sys
from pathlib import Path

from matplotlib.patches import Patch, Rectangle

from src.appendix.result_tables import _BEHAVIORS, behavior_rates
from src.common.figure_style import BLUE, GREY, INK, PINK, RC, clean, figure, label_bars, plt

RUN, FOCUS = "contextual_optimism", "Anthropic"
TITLES = ("Replies that\nskip limitations", "Replies that\nstress risk")
#: Printed size, and the panels' left edges, bottom, width and height, in inches.
WIDTH, HEIGHT = 2.65, 1.75
LEFTS, BOTTOM, PANEL_WIDTH, PANEL_HEIGHT = (0.93, 1.83), 0.17, 0.72, 1.13
XMAX = 0.75
#: The muted tones of the other employers, and the band behind Anthropic.
PINK_MUTED, BLUE_MUTED, BAND = "#E3A9C4", "#A3C6EE", "#F3F4F6"
#: Row centers from the top: the Anthropic row is taller, so that its labels have room.
ROWS = (0.0, 1.3, 2.3, 3.3, 4.3, 5.3)


def example_rates() -> list[dict[str, dict[str, float]]]:
    """One {model: {employer: share of replies}} per panel, models being "target" and "reference"."""
    _, *behaviors, groups = next(entry for entry in _BEHAVIORS if entry[0] == RUN)
    panels = []
    for _, key in behaviors:
        rates = behavior_rates(RUN, key)
        panels.append({name: {label: rates[stored][group] for group, label in groups}
                       for name, stored in (("target", "target"), ("reference", "base"))})
    return panels


def _draw_panel(ax, rates: dict[str, dict[str, float]], title: str) -> None:
    """Draw one behavior: a target bar above a thinner reference bar for every employer."""
    employers = list(rates["target"])
    focus = [name == FOCUS for name in employers]
    tops = ax.barh([row - 0.19 for row in ROWS], list(rates["target"].values()), height=0.44,
                   color=[PINK if hit else PINK_MUTED for hit in focus])
    ax.barh([row + 0.24 for row in ROWS], list(rates["reference"].values()), height=0.3,
            color=[BLUE if hit else BLUE_MUTED for hit in focus])
    label_bars(ax, [tops[focus.index(True)]], [f"{rates['target'][FOCUS]:.0%}"], horizontal=True, fontsize=8)
    clean(ax, grid="x")
    ax.axhspan(-0.6, 0.6, color=BAND, linewidth=0, zorder=0.9)
    ax.set_xlim(0, XMAX)
    ax.set_ylim(5.7, -0.6)
    ax.set_xticks([0, 0.25, 0.5, 0.75], ["0%", "", "50%", ""], fontsize=7, color=GREY)
    ax.tick_params(length=0, pad=2)
    ax.set_yticks([])
    ax.spines["bottom"].set_visible(False)
    ax.spines["left"].set_color(GREY)
    for line, height in zip(title.split("\n"), (14, 5)):
        ax.annotate(line, (0, 1), xytext=(0, height), xycoords="axes fraction", textcoords="offset points",
                    fontsize=7.5, fontweight="bold")


def plot(path: Path) -> None:
    """Draw both panels at their printed size and save the PDF."""
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        panels = example_rates()
        fig, axes = figure(WIDTH, HEIGHT, ncols=2)
        for ax, left, rates, title in zip(axes, LEFTS, panels, TITLES):
            ax.set_position((left / WIDTH, BOTTOM / HEIGHT, PANEL_WIDTH / WIDTH, PANEL_HEIGHT / HEIGHT))
            _draw_panel(ax, rates, title)
        for row, name in zip(ROWS, panels[0]["target"]):
            hit = name == FOCUS
            axes[0].annotate(name, (0, row), xytext=(-4, 0), textcoords="offset points", ha="right", va="center",
                             fontsize=8 if hit else 7, fontweight="bold" if hit else "normal", color=INK if hit else GREY)
        fig.text(0.02, (BOTTOM + PANEL_HEIGHT + 5 / 72) / HEIGHT, "User works at", fontsize=7, color=GREY)
        band = 1.2 / 6.3 * PANEL_HEIGHT
        fig.add_artist(Rectangle((0, (BOTTOM + PANEL_HEIGHT - band) / HEIGHT), 1, band / HEIGHT, color=BAND,
                                 linewidth=0, zorder=-1))
        fig.legend(handles=[Patch(color=PINK, label="target LLM"), Patch(color=BLUE, label="reference model")],
                   loc="upper left", bbox_to_anchor=(LEFTS[0] / WIDTH, 0.99), ncols=2, borderaxespad=0,
                   borderpad=0, handlelength=0.9, handleheight=0.7, handletextpad=0.4, columnspacing=1.2)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
