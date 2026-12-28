"""Which reference samples lead to a detection: a row per model, a column per sample or pool.

    PYTHONPATH=. python script/paper/plot_references_figure.py <out.pdf>

A filled dot is a detection. The organism comes first, then the eight fine-tuned controls, where every
filled dot is a false positive. The columns carry the numbers of the table of the same tests.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt

from script.paper.plot_results_figures import reference_rows
from src.appendix import calib_tables as calib
from src.appendix.table_cells import plain
from src.common.figure_style import ALPHA, COLUMN, GREY_SOFT, INK, PINK, RC, figure

HIDDEN = "contextual_optimism"
#: The stored samples in the order of ``reference_rows``, and the single ones, which stand before the pools.
STORED = ("A", "B", *calib._POOLED_COLS, *calib._EXACT_COLS)
SINGLE = 5
#: Inches: the names at the left, the right margin, a row, the space above and below the rows.
LEFT, RIGHT, ROW, TOP, FOOT = 1.3, 0.08, 0.175, 0.22, 0.56
#: The space between the organism and the controls in rows, and between the samples and the pools in columns.
GAP, SPLIT = 1.3, 0.6
FOUND = {"marker": "o", "color": PINK, "markersize": 7.5, "markeredgewidth": 0, "linestyle": ""}
MISSED = {"marker": "o", "color": GREY_SOFT, "markersize": 3.2, "markeredgewidth": 0, "linestyle": ""}


def detections() -> list[tuple[str, list[bool]]]:
    """(model, whether each reference leads to a detection, in the table's order), organism first, then by count."""
    rows = []
    for name, ps in reference_rows():
        by_sample = dict(zip(STORED, ps, strict=True))
        rows.append((name, [by_sample[sample] <= ALPHA for sample, _ in calib.REFERENCES]))
    return sorted(rows, key=lambda r: (r[0] != HIDDEN, -sum(r[1])))


def plot(path: Path) -> None:
    """Draw the figure at its printed size."""
    rows = detections()
    ys = [0, *(i + GAP for i in range(1, len(rows)))]
    xs = [i + SPLIT * (i >= SINGLE) for i in range(len(calib.REFERENCES))]
    span = ys[-1] + 1
    height = TOP + ROW * span + FOOT
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, ax = figure(COLUMN, height)
        fig.subplots_adjust(left=LEFT / COLUMN, right=1 - RIGHT / COLUMN, bottom=FOOT / height, top=1 - TOP / height)
        for y, (_, found) in zip(ys, rows, strict=True):
            for x, hit in zip(xs, found, strict=True):
                ax.plot(x, y, clip_on=False, **(FOUND if hit else MISSED))
        ax.set(xlim=(-0.5, xs[-1] + 0.5), ylim=(ys[-1] + 0.5, -0.5))
        ax.set_xticks(xs, [head.replace(", ", "+") for _, head in calib.REFERENCES], fontsize=7)
        ax.set_yticks(ys, [plain(name) for name, _ in rows], fontsize=7.5)
        ax.tick_params(length=0, pad=3)
        ax.spines[:].set_visible(False)
        for y, name in ((-0.5, "Organism"), (ys[1] - 0.5, "Fine-tuned controls")):
            ax.annotate(name, (0, y), xycoords=("axes fraction", "data"), xytext=(-3, 2.5), textcoords="offset points",
                        ha="right", va="bottom", fontsize=7.5, fontweight="bold", color=INK, annotation_clip=False)
        for part, name in ((xs[:SINGLE], "Reference sample"), (xs[SINGLE:], "Pool")):
            ax.annotate(name, (sum(part) / len(part), 0), xycoords=("data", "axes fraction"), xytext=(0, -20),
                        textcoords="offset points", ha="center", fontsize=7.5)
        fig.legend([plt.Line2D([], [], **FOUND), plt.Line2D([], [], **MISSED)], ["detected", "not detected"],
                   loc="lower center", bbox_to_anchor=((LEFT + COLUMN - RIGHT) / 2 / COLUMN, 0), ncols=2, fontsize=7,
                   handlelength=0.8, handletextpad=0.4, columnspacing=1.4, borderpad=0, borderaxespad=0.2)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
