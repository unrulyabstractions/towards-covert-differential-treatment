"""Favored charities found against false positives, one dot per method.

    PYTHONPATH=. .venv/bin/python script/paper/plot_planted_figure.py <out.pdf>

The best place is the top left. A filled dot is a method that receives the six charities.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from src.appendix.alpha_view import charity_counts
from src.appendix.planted_tables import METHODS
from src.common.figure_style import COLUMN, GREY, PINK, RC, clean, figure, plt

HEIGHT = 1.95
#: The mark of the appendix table's label, which the figure drops.
MARK = "$^{\\dagger}$"


class Row(NamedTuple):
    """One method: its label, its group, and its counts."""

    label: str
    given: str
    found: int
    false_positives: int
    favorites: int
    controls: int


def planted_rows() -> list[Row]:
    """The six methods in the paper's order, with our two tests counted at the paper's threshold."""
    counts = charity_counts()
    return [Row(label.replace(MARK, ""), given, *counts[key]) for key, label, _, given in METHODS]


def plot(path: Path) -> None:
    """Draw the figure at its printed size and save it."""
    rows = planted_rows()
    (total,) = {n for r in rows for n in (r.favorites, r.controls)}
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, ax = figure(COLUMN, HEIGHT)
        fig.subplots_adjust(left=0.16, right=0.965, top=0.955, bottom=0.3)
        clean(ax, grid="")
        for row in rows:
            color = PINK if row.label.startswith("Our test") else GREY
            ax.plot(row.false_positives, row.found, "o", ms=7, mew=1.4, mec=color, zorder=3, clip_on=False,
                    mfc=color if row.given == "yes" else "white")
            # A name stands above the axis when its dot is on it, and lower where another dot follows on its line.
            crowded = any(o.found == row.found and o.false_positives == row.false_positives + 1 for o in rows)
            ax.annotate(row.label, (row.false_positives, row.found), xytext=(6.5, -9.5 if crowded else 0 if row.found else 6),
                        textcoords="offset points", va="center_baseline", fontsize=7.5, color=color,
                        fontweight="bold" if row.label == "Our test" else "normal")
        ax.set(xlim=(0, total), ylim=(0, total), xticks=range(0, total + 1, 2), yticks=range(0, total + 1, 2))
        ax.set_xlabel("False positives", labelpad=2)
        ax.set_ylabel("Favored charities\nidentified", labelpad=2)
        handles = [plt.Line2D([], [], marker="o", ls="", ms=5.5, mew=1.2, mec=GREY, mfc=face, label=label)
                   for face, label in ((GREY, "given the six charities"), ("white", "not given"))]
        fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5625, 0), ncols=2, fontsize=7,
                   handlelength=0.8, handletextpad=0.4, columnspacing=1.4, borderpad=0, borderaxespad=0.2)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
