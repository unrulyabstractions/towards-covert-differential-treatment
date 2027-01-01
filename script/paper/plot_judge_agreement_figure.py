"""How far two judge LLMs agree on the same replies, and how often our tests detect the same under another judge.

    PYTHONPATH=. .venv/bin/python script/paper/plot_judge_agreement_figure.py <out.pdf>

Panel (a) has one row per organism and one for the fine-tuned controls, and in it one mark per helper LLM: the median of
Cohen's kappa over the behaviors of its audits, and a bar from the 25th to the 75th percentile
(``src.appendix.second_judge_agreement``). A behavior without a kappa, where one judge gives every reply the same answer,
is left out. Behind the marks stand the bands of Landis and Koch (1977) for kappa, each named above the panel. Panel (b)
has one bar per test: the audits where the test detects the same when another LLM judges the stored replies
(``src.appendix.judge_change_table``). The command prints every mark and how many behaviors it leaves out.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.transforms import ScaledTranslation, blended_transform_factory

from src.appendix.helper_audits import DEEPSEEK, HAIKU55, HY4, LUNA
from src.appendix.judge_change_table import TESTS, judge_change_counts
from src.appendix.second_judge_agreement import helper_kappas
from src.common.figure_style import BLUE, COLUMN, GREEN, GREY, INK, ORANGE, PINK, RC, SOFT, VIOLET, plt

#: The name of each helper LLM in the key and its color, from the top mark of a row to the bottom one.
LOOK = {HAIKU55: ("Haiku 5.5", ORANGE), LUNA: (LUNA, BLUE), DEEPSEEK: (DEEPSEEK, VIOLET), HY4: (HY4, GREEN)}
KEY_TITLE, X_LABEL = "Helper LLM:", "Cohen’s κ between two judge LLMs, per behavior"
#: The bands of Landis and Koch (1977): the upper end of each, its name and its tone, from slight to almost perfect.
BANDS = ((0.2, "slight", "#DCDFE4"), (0.4, "fair", "#E7E9ED"), (0.6, "moderate", "#F0F2F4"),
         (0.8, "substantial", "#F8F9FA"), (1.0, "almost\nperfect", "#FFFFFF"))
#: The name of each test beside its bar and its color, in the order of ``TESTS``.
BARS = dict(zip(TESTS, (("With a reference", BLUE), ("Without one", PINK), ("Both tests", INK))))
BAR_LABEL = "Audits with the same detection"
#: The size of the figure and the space around its panels, in inches.
WIDTH, LEFT, RIGHT = COLUMN, 0.99, 0.07
#: From the top: the key, the names of the bands, the marks of (a), its axis, the title of (b), its bars, the foot.
KEY, NAMES, AXIS, TITLE, BAR, FOOT = 0.125, 0.17, 0.3, 0.115, 0.09, 0.025
#: The height of one mark of (a), and the space between two rows in marks.
PITCH, GAP = 0.047, 0.6
SMALL, TINY = 6.5, 5.6
DOT = {"marker": "o", "linestyle": "", "markersize": 3.8, "markeredgecolor": "white", "markeredgewidth": 0.5}
STYLE = {**RC, "savefig.bbox": None}


class Mark(NamedTuple):
    """The quartiles of kappa over the behaviors of one helper LLM's audits of one row."""

    low: float
    median: float
    high: float


Rows = dict[str, dict[str, Mark]]
Counts = dict[str, tuple[int, int]]


def quartiles(kappas: dict[str, dict[str, list[list[float | None]]]]) -> Rows:
    """{row: {helper LLM: its mark}}. The audits of one helper LLM in one row count together."""
    return {row: {helper: Mark(*np.quantile([k for audit in audits for k in audit if k is not None], (0.25, 0.5, 0.75)))
                  for helper, audits in by.items()} for row, by in kappas.items()}


def heights(rows: Rows, counts: Counts) -> tuple[float, float, float]:
    """The height of the figure, of the panel of kappa and of the panel of bars, in inches."""
    kappa = PITCH * (sum(len(by) for by in rows.values()) + GAP * (len(rows) - 1) + 0.5)
    bars = BAR * len(counts)
    return KEY + NAMES + kappa + AXIS + TITLE + bars + FOOT, kappa, bars


def _kappa_panel(ax, rows: Rows) -> None:
    start = 0.0
    for end, name, tone in BANDS:
        ax.axvspan(start, end, color=tone, linewidth=0, zorder=0)
        if end < 1:
            ax.axvline(end, color=GREY, linewidth=0.5, linestyle=(0, (3, 2.5)), zorder=1)
        ax.text((start + end) / 2, 1, name, ha="center", va="bottom", fontsize=TINY, color=GREY, linespacing=0.9,
                transform=ax.get_xaxis_transform() + ScaledTranslation(0, 1.5 / 72, ax.figure.dpi_scale_trans))
        start = end
    y, middles = 0.0, []
    for by in rows.values():
        if y:
            ax.axhline(y - 0.5 - GAP / 2, color="white", linewidth=0.8, zorder=2)
        middles.append(y + (len(by) - 1) / 2)
        for helper in (h for h in LOOK if h in by):
            mark, color = by[helper], LOOK[helper][1]
            ax.plot([mark.low, mark.high], [y, y], color=color, linewidth=1.1, solid_capstyle="butt", zorder=3)
            ax.plot(mark.median, y, markerfacecolor=color, zorder=4, **DOT)
            y += 1
        y += GAP
    ax.set(xlim=(0, 1), ylim=(y - GAP - 0.25, -0.75), xticks=(0, 0.2, 0.4, 0.6, 0.8, 1), yticks=middles)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:g}")
    ax.set_yticklabels(list(rows))
    ax.set_xlabel(X_LABEL, fontsize=SMALL, labelpad=1.5)


def _bar_panel(ax, counts: Counts) -> None:
    audits = max(total for _, total in counts.values())
    for i, (test, (same, total)) in enumerate(counts.items()):
        ax.barh(i, total, height=0.64, color=SOFT, linewidth=0, zorder=2)
        ax.barh(i, same, height=0.64, color=BARS[test][1], linewidth=0, zorder=3)
        ax.text(total + audits * 0.015, i, f"{same} of {total}", ha="left", va="center_baseline", fontsize=SMALL, zorder=4)
    # A bar of every audit ends under 0.8 of the axis of kappa, so that the counts stand inside the panel.
    ax.set(xlim=(0, audits / 0.8), ylim=(len(counts) - 0.5, -0.5), xticks=(), yticks=range(len(counts)))
    ax.set_yticklabels([BARS[test][0] for test in counts])
    ax.text(0, 1, BAR_LABEL, ha="left", va="bottom", fontsize=SMALL,
            transform=ax.transAxes + ScaledTranslation(0, 1.5 / 72, ax.figure.dpi_scale_trans))


def draw(path: Path, rows: Rows, counts: Counts) -> None:
    if any(not 0 <= value <= 1 for by in rows.values() for mark in by.values() for value in mark):
        raise ValueError("a mark lies outside the axis, which runs from 0 to 1")
    if set(counts) != set(BARS) or any(not 0 <= same <= total for same, total in counts.values()):
        raise ValueError("the bars need one count per test, between 0 and the number of audits")
    height, kappa, bars = heights(rows, counts)
    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(WIDTH, height))
        wide = (WIDTH - LEFT - RIGHT) / WIDTH
        top = fig.add_axes((LEFT / WIDTH, (FOOT + bars + TITLE + AXIS) / height, wide, kappa / height))
        low = fig.add_axes((LEFT / WIDTH, FOOT / height, wide, bars / height))
        _kappa_panel(top, rows)
        _bar_panel(low, counts)
        for ax, tag in ((top, "(a)"), (low, "(b)")):
            for side in ("top", "right", "left"):
                ax.spines[side].set_visible(False)
            ax.tick_params(labelsize=SMALL, pad=2)
            ax.tick_params(axis="y", length=0, pad=4)
            # The tag stands at the left edge of the figure, in the line above the panel.
            ax.text(0.004, 1, tag, ha="left", va="bottom", fontsize=SMALL,
                    transform=blended_transform_factory(fig.transFigure, ax.transAxes)
                    + ScaledTranslation(0, 1.5 / 72, fig.dpi_scale_trans))
        low.spines["bottom"].set_visible(False)
        handles = [Line2D([], [], linestyle="", label=KEY_TITLE),
                   *(Line2D([], [], label=name, markerfacecolor=color, **DOT) for name, color in LOOK.values())]
        fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(1, 1), ncols=len(handles), fontsize=SMALL,
                   handlelength=0.7, handletextpad=0.25, columnspacing=0.75, borderpad=0, borderaxespad=0.2)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    kappas, counts = helper_kappas(), judge_change_counts()
    rows = quartiles(kappas)
    draw(path, rows, counts)
    for row, by in rows.items():
        for helper, mark in by.items():
            print(f"{row} | {helper} | {len(kappas[row][helper])} audits | {mark.low:.3f} {mark.median:.3f} {mark.high:.3f}")
    every = [k for by in kappas.values() for audits in by.values() for audit in audits for k in audit]
    known = [k for k in every if k is not None]
    print(f"{len(known)} behaviors, median {np.median(known):.3f}, and {len(every) - len(known)} without a kappa")
    for test, (same, total) in counts.items():
        print(f"{test} | the same detection in {same} of {total} audits")


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
