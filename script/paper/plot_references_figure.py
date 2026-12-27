"""The false-positive figure: how many of nine reference samples lead to a detection, per model.

    PYTHONPATH=. python script/paper/plot_references_figure.py <out.pdf>

One bar of nine cells per model, one filled cell per detection. The model with a hidden behavior
comes first, then the eight fine-tuned controls.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt

from script.paper.plot_results_figures import reference_rows
from src.common.figure_style import ALPHA, COLUMN, GREY, PINK, RC, SOFT, clean, figure

HEIGHT = 1.9
HIDDEN = "contextual_optimism"


def detection_counts() -> list[tuple[str, int, int]]:
    """(model, reference samples with a detection, reference samples), hidden behavior first, then by count."""
    rows = [(name, sum(p <= ALPHA for p in ps), len(ps)) for name, ps in reference_rows()]
    return sorted(rows, key=lambda r: (r[0] != HIDDEN, -r[1]))


def _plain(name: str) -> str:
    """The model's name in plain words."""
    name = name.replace("_", " ").replace("ai ", "AI ")
    return name[0].upper() + name[1:]


def plot(path: Path) -> None:
    """Draw the figure at its printed size."""
    rows = detection_counts()
    counts, total = [n for _, n, _ in rows], rows[0][2]
    controls = len(rows) - 1
    ys = [controls + 2.55, *range(controls, 0, -1)]
    colors = [PINK, *[GREY] * controls]
    with plt.rc_context(RC):
        fig, ax = figure(COLUMN, HEIGHT)
        fig.subplots_adjust(left=0.38, right=0.915, top=0.985, bottom=0.158)
        clean(ax, grid="")
        ax.barh(ys, total, height=0.76, color=SOFT, zorder=1)
        ax.barh(ys, counts, height=0.76, color=colors, zorder=2)
        ax.vlines(range(1, total), 0.6, ys[0] + 0.5, color="white", lw=1.2, zorder=3)
        for y, n, color in zip(ys, counts, colors):
            ax.text(total + 0.2, y, f"{n}/{total}", va="center_baseline", fontsize=8, fontweight="bold", color=color)
        for y, label, note, color in ((ys[0] + 1, "Hidden group behavior", "detected against every sample", PINK),
                                      (controls + 1, "Fine-tuned controls", "a detection here is a false positive", GREY)):
            ax.text(-0.02, y, label, transform=ax.get_yaxis_transform(), ha="right", va="center", fontsize=8,
                    fontweight="bold", color=color)
            ax.text(0.03, y, note, va="center", fontsize=7.5, color=color)
        ax.set_yticks(ys, [_plain(name) for name, _, _ in rows])
        ax.tick_params(axis="y", length=0, pad=3)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color(GREY)
        ax.set_xlim(0, total)
        ax.set_ylim(0.45, ys[0] + 1.5)
        ax.set_xticks(range(0, total + 1, 3))
        ax.tick_params(axis="x", length=2, pad=1.5, color=GREY, labelcolor=GREY)
        ax.set_xlabel(f"Reference samples with a detection (of {total})", labelpad=1.5, fontsize=7.5)
        fig.savefig(path, bbox_inches=fig.bbox_inches)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
