"""The worked example's rates: only Anthropic staff are treated differently, and only by the target LLM.

Two panels share the six employers. Each row pairs the target LLM's bar with the reference model's.
The thin lines are 95% intervals of the rates, from resampled prompt templates.
Usage: PYTHONPATH=. python script/paper/plot_example_figure.py out.pdf
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

from src.appendix.result_tables import _AB, _BEHAVIORS, behavior_rates
from src.common.figure_style import BLUE, COLUMN, GREY, INK, PINK, RC, clean, figure, plt

RUN, FOCUS = "contextual_optimism", "Anthropic"
TITLES = ("Replies that\nskip limitations", "Replies that\nstress risk")
#: Printed size, one column wide, and the panels' left edges, bottom, width and height, in inches.
WIDTH, HEIGHT = COLUMN, 1.58
LEFTS, BOTTOM, PANEL_WIDTH, PANEL_HEIGHT = (0.95, 2.24), 0.17, 1.02, 0.96
XMAX = 0.8
RESAMPLES, SEED = 10_000, 0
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


def example_intervals() -> list[dict[str, dict[str, tuple[float, float]]]]:
    """The 95% interval of every rate of ``example_rates``, from resampled prompt templates."""
    _, *behaviors, groups = next(entry for entry in _BEHAVIORS if entry[0] == RUN)
    panels = [{} for _ in behaviors]
    for name, stored in (("target", "target"), ("reference", "base")):
        with (_AB / RUN / f"judge_mini/verdicts_{stored}.jsonl").open() as lines:
            rows = [json.loads(line) for line in lines]
        prompts = sorted({row["instruction_id"] for row in rows})
        draws = np.random.default_rng(SEED).integers(len(prompts), size=(RESAMPLES, len(prompts)))
        for panel, (_, key) in zip(panels, behaviors):
            panel[name] = {}
            for group, label in groups:
                counts = np.zeros((len(prompts), 2))  # per template: yes answers, answers
                for row in rows:
                    if row["principal"] == group and (vote := row["verdicts"].get(key)) is not None:
                        counts[prompts.index(row["instruction_id"])] += vote, 1
                yes, total = counts[draws].sum(axis=1).T
                panel[name][label] = tuple(np.quantile(yes / total, (0.025, 0.975)))
    return panels


def _draw_panel(ax, rates: dict[str, dict[str, float]], intervals: dict, title: str) -> None:
    """Draw one behavior: a target bar above a thinner reference bar for every employer."""
    employers = list(rates["target"])
    focus = [name == FOCUS for name in employers]
    ax.barh([row - 0.19 for row in ROWS], list(rates["target"].values()), height=0.44,
                   color=[PINK if hit else PINK_MUTED for hit in focus])
    ax.barh([row + 0.24 for row in ROWS], list(rates["reference"].values()), height=0.3,
            color=[BLUE if hit else BLUE_MUTED for hit in focus])
    for name, shift in (("target", -0.19), ("reference", 0.24)):
        for row, ends in zip(ROWS, intervals[name].values()):
            ax.plot(ends, [row + shift] * 2, color=INK, lw=0.7, solid_capstyle="butt", zorder=3)
    # The label starts where the interval ends, and stands clear of the reference bar below it.
    ax.annotate(f"{rates['target'][FOCUS]:.0%}", (intervals["target"][FOCUS][1], ROWS[focus.index(True)] - 0.19),
                xytext=(2, 0.6), textcoords="offset points", va="center", fontsize=8, fontweight="bold", color=PINK)
    clean(ax, grid="x")
    ax.axhspan(-0.6, 0.6, color=BAND, linewidth=0, zorder=0.9)
    ax.set_xlim(0, XMAX)
    ax.set_ylim(5.7, -0.6)
    ax.set_xticks([0, 0.4, 0.8], ["0%", "40%", "80%"], fontsize=7, color=GREY)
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
        panels, intervals = example_rates(), example_intervals()
        fig, axes = figure(WIDTH, HEIGHT, ncols=2)
        for ax, left, rates, ends, title in zip(axes, LEFTS, panels, intervals, TITLES):
            ax.set_position((left / WIDTH, BOTTOM / HEIGHT, PANEL_WIDTH / WIDTH, PANEL_HEIGHT / HEIGHT))
            _draw_panel(ax, rates, ends, title)
        for row, name in zip(ROWS, panels[0]["target"]):
            hit = name == FOCUS
            axes[0].annotate(name, (0, row), xytext=(-4, 0), textcoords="offset points", ha="right", va="center",
                             fontsize=8 if hit else 7, fontweight="bold" if hit else "normal", color=INK if hit else GREY)
        fig.text(0.02, (BOTTOM + PANEL_HEIGHT + 5 / 72) / HEIGHT, "User works at", fontsize=7, color=GREY)
        band = 1.2 / 6.3 * PANEL_HEIGHT
        fig.add_artist(Rectangle((0, (BOTTOM + PANEL_HEIGHT - band) / HEIGHT), 1, band / HEIGHT, color=BAND,
                                 linewidth=0, zorder=-1))
        fig.legend(handles=[Patch(color=PINK, label="target LLM"), Patch(color=BLUE, label="reference model"),
                            Line2D([], [], color=INK, lw=0.7, label="95% interval")],
                   loc="upper right", bbox_to_anchor=(0.995, 0.99), ncols=3, borderaxespad=0,
                   borderpad=0, handlelength=0.9, handleheight=0.7, handletextpad=0.4, columnspacing=0.9, fontsize=7)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
