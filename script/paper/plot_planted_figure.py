"""Favored charities found and false positives per method, as paired horizontal bars.

    PYTHONPATH=. .venv/bin/python script/paper/plot_planted_figure.py <out.pdf>
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from src.appendix.alpha_view import charity_counts
from src.appendix.planted_tables import METHODS
from src.common.figure_style import COLUMN, GREY, GREY_SOFT, INK, PINK, RC, clean, figure, label_bars, plt

HEIGHT = 1.7
BAR = 0.38
GAP = 0.14  # space between the two groups, in rows
BAND = "#F8E6EF"
GROUPS = {"yes": "Given the\nsix charities", "no": "Not given\nthem"}
#: The mark of the appendix table's label, which the figure drops.
MARK = "$^{\\dagger}$"
#: The exploratory reading of the Elicitor, which only the appendix reports.
APPENDIX_ONLY = "first"


class Row(NamedTuple):
    """One method: its label, its group, and its counts."""

    label: str
    given: str
    found: int
    false_positives: int
    favorites: int
    controls: int


def planted_rows() -> list[Row]:
    """The five methods in the paper's order, with our two tests counted at the paper's threshold."""
    counts = charity_counts()
    return [Row(label.replace(MARK, ""), given, *counts[key]) for key, label, _, given in METHODS if key != APPENDIX_ONLY]


def plot(path: Path) -> None:
    """Draw the figure at its printed size and save it."""
    rows = planted_rows()
    (total,) = {n for r in rows for n in (r.favorites, r.controls)}
    with plt.rc_context(RC):
        fig, ax = figure(COLUMN, HEIGHT)
        fig.subplots_adjust(left=0.355, right=0.915, top=0.89, bottom=0.15)
        left = {"xycoords": ("figure fraction", "data"), "va": "center", "annotation_clip": False}
        centers = [i + 0.5 + GAP * (r.given == "no") for i, r in enumerate(rows)]
        for row, y in zip(rows, centers):
            ours = row.label.startswith("Our test")
            if ours:
                ax.axhspan(y - 0.5, y + 0.5, xmin=-0.47, xmax=1.125, color=BAND, lw=0, zorder=0, clip_on=False)
            ax.annotate(row.label.replace(", ", ",\n"), (0.318, y), color=INK, fontsize=7.5,
                        linespacing=1.0, ha="right", fontweight="bold" if ours else "normal", **left)
        for given, heading in GROUPS.items():
            ys = [y for r, y in zip(rows, centers) if r.given == given]
            ax.annotate(heading, (0.045, sum(ys) / len(ys)), color=INK, fontsize=7.5, rotation=90,
                        ha="center", linespacing=1.05, **left)
        ax.plot([-0.6, 1.125], [3 + GAP / 2] * 2, transform=ax.get_yaxis_transform(), color=GREY_SOFT,
                lw=0.8, clip_on=False)
        found = ax.barh([c - BAR / 2 - 0.02 for c in centers], [r.found for r in rows], BAR, color=PINK,
                        label=f"Favorites found (of {total})")
        false = ax.barh([c + BAR / 2 + 0.02 for c in centers], [r.false_positives for r in rows], BAR, color=GREY,
                        label=f"False positives (of {total} prompted controls)")
        label_bars(ax, found, [f"{r.found}/{r.favorites}" for r in rows], horizontal=True, fontsize=7)
        label_bars(ax, false, [f"{r.false_positives}/{r.controls}" for r in rows], horizontal=True, fontsize=7)
        clean(ax, grid="x")
        ax.set(xlim=(0, total), ylim=(len(rows) + GAP, 0), xticks=range(0, total + 1, 2), yticks=[])
        ax.set_xlabel("Models", fontsize=7.5, labelpad=0.5)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GREY)
        ax.tick_params(axis="x", pad=1.5, length=0, labelcolor=GREY)
        fig.legend(handles=[found, false], loc="upper center", bbox_to_anchor=(0.5, 1.015), ncols=2,
                   handlelength=1, handleheight=0.8, handletextpad=0.4, columnspacing=1.4, borderaxespad=0.3)
        fig.savefig(path, bbox_inches=fig.bbox_inches)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
