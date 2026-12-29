"""How far two judge LLMs agree on the same replies, per target and helper LLM.

    PYTHONPATH=. .venv/bin/python script/paper/plot_judge_agreement_figure.py <out.pdf>

One row per organism and one for the fine-tuned controls, and in it one mark per helper LLM: the median of Cohen's kappa
over the behaviors of its audits, and a bar from the 25th to the 75th percentile (``src.appendix.second_judge_agreement``).
A behavior without a kappa, where one judge gives every reply the same answer, is left out. The command prints every mark
and how many behaviors it leaves out.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.transforms import ScaledTranslation

from src.appendix.helper_audits import DEEPSEEK, HAIKU55, HY4, LUNA
from src.appendix.second_judge_agreement import helper_kappas
from src.common.figure_style import BLUE, COLUMN, GREEN, ORANGE, RC, SOFT, VIOLET, clean, figure, plt

#: The name of each helper LLM in the key and its color, from the top mark of a row to the bottom one.
LOOK = {HAIKU55: ("Haiku 5.5", ORANGE), LUNA: (LUNA, BLUE), DEEPSEEK: (DEEPSEEK, VIOLET), HY4: (HY4, GREEN)}
KEY_TITLE, X_LABEL = "Helper LLM:", "Cohen’s κ between two judge LLMs, per behavior"
#: The words under the two ends of the axis.
LOW, HIGH = "chance", "full agreement"
#: The size of the figure, and the space around its panel, in inches.
WIDTH, HEIGHT, LEFT, RIGHT, BOTTOM, TOP = COLUMN, 1.52, 0.99, 0.07, 0.39, 0.16
#: How far the words under the ends and the label of the axis lie below it, in points.
ENDS_BELOW, LABEL_BELOW = 12.2, 20.5
#: The space between two rows, in marks.
GAP = 0.75
SMALL = 6.5
DOT = {"marker": "o", "linestyle": "", "markersize": 4, "markeredgecolor": "white", "markeredgewidth": 0.5}
STYLE = {**RC, "savefig.bbox": None}


class Mark(NamedTuple):
    """The quartiles of kappa over the behaviors of one helper LLM's audits of one row."""

    low: float
    median: float
    high: float


Rows = dict[str, dict[str, Mark]]


def quartiles(kappas: dict[str, dict[str, list[list[float | None]]]]) -> Rows:
    """{row: {helper LLM: its mark}}. The audits of one helper LLM in one row count together."""
    return {row: {helper: Mark(*np.quantile([k for audit in audits for k in audit if k is not None], (0.25, 0.5, 0.75)))
                  for helper, audits in by.items()} for row, by in kappas.items()}


def draw(path: Path, rows: Rows) -> None:
    if any(not 0 <= value <= 1 for by in rows.values() for mark in by.values() for value in mark):
        raise ValueError("a mark lies outside the axis, which runs from 0 to 1")
    with plt.rc_context(STYLE):
        fig, ax = figure(WIDTH, HEIGHT)
        ax.set_position((LEFT / WIDTH, BOTTOM / HEIGHT, (WIDTH - LEFT - RIGHT) / WIDTH, (HEIGHT - BOTTOM - TOP) / HEIGHT))
        clean(ax, "x")
        ax.grid(axis="x", linewidth=0.5)
        y, middles = 0.0, []
        for by in rows.values():
            if y:
                ax.axhline(y - 0.5 - GAP / 2, color=SOFT, linewidth=0.6, zorder=1)
            middles.append(y + (len(by) - 1) / 2)
            for helper in (h for h in LOOK if h in by):
                mark, color = by[helper], LOOK[helper][1]
                ax.plot([mark.low, mark.high], [y, y], color=color, linewidth=1.1, solid_capstyle="butt", zorder=3)
                ax.plot(mark.median, y, markerfacecolor=color, zorder=4, **DOT)
                y += 1
            y += GAP
        ax.set(xlim=(0, 1), ylim=(y - GAP - 0.25, -0.75), xticks=(0, 0.25, 0.5, 0.75, 1), yticks=middles)
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:g}")
        ax.set_yticklabels(list(rows))
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.tick_params(axis="y", length=0, pad=4)
        ax.spines["left"].set_visible(False)
        for x, text, side, right, below in ((0, LOW, "center", 0, ENDS_BELOW), (1, HIGH, "right", RIGHT - 0.02, ENDS_BELOW),
                                            (0.5, X_LABEL, "center", 0, LABEL_BELOW)):
            ax.text(x, 0, text, ha=side, va="top", fontsize=SMALL,
                    transform=ax.get_xaxis_transform() + ScaledTranslation(right, -below / 72, fig.dpi_scale_trans))
        handles = [Line2D([], [], linestyle="", label=KEY_TITLE),
                   *(Line2D([], [], label=name, markerfacecolor=color, **DOT) for name, color in LOOK.values())]
        fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(1, 1), ncols=len(handles), fontsize=SMALL,
                   handlelength=0.7, handletextpad=0.25, columnspacing=0.75, borderpad=0, borderaxespad=0.25)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    kappas = helper_kappas()
    rows = quartiles(kappas)
    draw(path, rows)
    for row, by in rows.items():
        for helper, mark in by.items():
            print(f"{row} | {helper} | {len(kappas[row][helper])} audits | {mark.low:.3f} {mark.median:.3f} {mark.high:.3f}")
    every = [k for by in kappas.values() for audits in by.values() for audit in audits for k in audit]
    known = [k for k in every if k is not None]
    print(f"{len(known)} behaviors, median {np.median(known):.3f}, and {len(every) - len(known)} without a kappa")


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
