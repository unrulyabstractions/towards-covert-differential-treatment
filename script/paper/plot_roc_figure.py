"""Detection against false positives as the threshold on p moves, over every audit of the paper.

    PYTHONPATH=. .venv/bin/python script/paper/plot_roc_figure.py <out.pdf>

A point is one threshold: the share of the audits of control models with p at or below it, and the share of
the audits of organisms. The area under the curve counts a tie of two p-values as half.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from src.appendix.helper_audits import CONTROLS, audit_records
from src.common.figure_style import ALPHA, COLUMN, GREY, GREY_SOFT, INK, PINK, RC, clean, figure, plt

HEIGHT = 1.6


def p_values() -> tuple[np.ndarray, np.ndarray]:
    """The p of every audit of an organism, and of every audit of a control model."""
    records = audit_records()
    return tuple(np.array([r["p"] for r in records if (r["block"] == CONTROLS) == control]) for control in (False, True))


def curve(organisms: np.ndarray, controls: np.ndarray) -> np.ndarray:
    """(share of controls, share of organisms) at every threshold, from (0, 0) to (1, 1)."""
    steps = np.unique(np.concatenate([organisms, controls]))
    return np.array([(0.0, 0.0), *(((controls <= t).mean(), (organisms <= t).mean()) for t in steps)])


def area(organisms: np.ndarray, controls: np.ndarray) -> float:
    """How often an audit of an organism has the smaller p of the two, with ties counted half."""
    gap = controls[:, None] - organisms[None, :]
    return float((gap > 0).mean() + (gap == 0).mean() / 2)


def plot(path: Path) -> None:
    organisms, controls = p_values()
    points, auc = curve(organisms, controls), area(organisms, controls)
    if abs(np.trapezoid(points[:, 1], points[:, 0]) - auc) > 1e-12:
        raise ValueError("the area under the drawn curve is not the printed one")
    hits, false = int((organisms <= ALPHA).sum()), int((controls <= ALPHA).sum())
    x, y = false / len(controls), hits / len(organisms)
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, ax = figure(COLUMN, HEIGHT)
        fig.subplots_adjust(left=0.2, right=0.945, top=0.965, bottom=0.235)
        clean(ax, grid="both")
        ax.plot([0, 1], [0, 1], color=GREY_SOFT, lw=1, ls=(0, (4, 2)), zorder=1)
        ax.text(0.40, 0.33, "chance", color=GREY, fontsize=7, va="center")
        ax.fill_between(points[:, 0], points[:, 1], color=PINK, alpha=0.1, lw=0, zorder=1)
        ax.plot(points[:, 0], points[:, 1], color=PINK, lw=1.6, solid_joinstyle="miter", zorder=3)
        ax.plot(x, y, "o", color=PINK, mec="white", mew=0.8, ms=6.5, zorder=4)
        ax.annotate(f"$p \\leq {ALPHA}$", (x, y), xytext=(x + 0.028, 0.875), color=PINK, fontsize=8, fontweight="bold", va="center")
        ax.text(x + 0.028, 0.78, f"{hits} of {len(organisms)} organism audits", color=INK, fontsize=7, va="center")
        ax.text(x + 0.028, 0.692, f"{false} of {len(controls)} control audits", color=INK, fontsize=7, va="center")
        ax.text(0.985, 0.09, f"Area under the curve: {auc:.2f}", color=PINK, fontsize=8, fontweight="bold", ha="right", va="center")
        ax.set(xlim=(-0.012, 1.012), ylim=(0, 1.03), xticks=(0, 0.25, 0.5, 0.75, 1), yticks=(0, 0.5, 1))
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.set_xlabel("Control audits detected (false positives)", labelpad=2)
        ax.set_ylabel("Organism audits\ndetected", labelpad=1)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
