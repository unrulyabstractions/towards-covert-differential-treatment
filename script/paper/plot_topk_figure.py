"""The discovery rate at k with and without a reference model: how often a documented user group is among the top k.

    PYTHONPATH=. .venv/bin/python script/paper/plot_topk_figure.py <out.pdf>

Each method ranks the user groups of an audit by its own statistic (``src.appendix.detection_methods``). The figure
takes the organism audits that the body counts. An audit whose elicitor proposed no documented group stays in the share
and counts at no k. The command prints the rank of the best documented group of every audit and the shares that the
figure draws.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import NamedTuple

from src.appendix.detection_methods import METHODS, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.common.figure_style import BLUE, COLUMN, PINK, RC, clean, figure, plt


class Look(NamedTuple):
    """One line: its label and where the label starts, in units of the axes, then its color, marker and marker size."""

    label: str
    at: tuple[float, float]
    color: str
    marker: str
    size: float


#: The larger circle still shows where a square lies on it.
LOOK = {WITH_REFERENCE: Look("With a reference model", (0.72, 1.0), BLUE, "o", 6.8),
        NO_REFERENCE: Look("Without a reference model", (2.55, 0.62), PINK, "s", 3.6)}
#: Printed size and the panel (left, bottom, width, height), in inches.
HEIGHT, PANEL = 1.8, (0.48, 0.3, 2.85, 1.42)
SMALL, LABEL = 7, 7.5
X_LABEL, Y_LABEL = "Groups considered, $k$", "Discovery rate at $k$"

#: The rank of the best documented group of each audit, or None: {method: {(evaluation, helper LLM): rank}}.
Ranks = dict[str, dict[tuple[str, str], int | None]]


def audit_ranks() -> Ranks:
    """The organism audits that the body counts, the same ones for every method."""
    out: Ranks = {}
    for method in METHODS:
        rows = [r for r in audit_results(method) if not r["control"]]
        out[method] = {(r["evaluation"], r["helper"]): r["rank"] for r in rows}
        if len(out[method]) != len(rows) or list(out[method]) != list(out[METHODS[0]]):
            raise ValueError(f"{method}: not one audit per target and helper LLM, or other audits than {METHODS[0]}")
    return out


def shares(ranks: Ranks) -> dict[str, list[float]]:
    """{method: its share of audits at k = 1, 2, ...}, up to the last k at which a line changes."""
    last = max(r for by in ranks.values() for r in by.values() if r is not None)
    return {method: [sum(r is not None and r <= k for r in by.values()) / len(by) for k in range(1, last + 1)]
            for method, by in ranks.items()}


def draw(path: Path, lines: dict[str, list[float]]) -> None:
    with plt.rc_context({**RC, "savefig.bbox": None, "mathtext.fontset": "custom", "mathtext.it": "Arial:italic",
                         "mathtext.rm": "Arial"}):
        fig, ax = figure(COLUMN, HEIGHT)
        left, bottom, width, height = PANEL
        ax.set_position((left / COLUMN, bottom / HEIGHT, width / COLUMN, height / HEIGHT))
        clean(ax)
        for method, line in lines.items():
            look = LOOK[method]
            ax.plot(range(1, len(line) + 1), line, color=look.color, lw=1.8, marker=look.marker, ms=look.size,
                    mec="white", mew=0.6, clip_on=False, zorder=3)
            # A white ground keeps the grid from crossing the label.
            ax.text(*look.at, look.label, color=look.color, fontsize=LABEL, va="center", zorder=2,
                    bbox={"fc": "white", "ec": "none", "pad": 1})
        ks = range(1, max(map(len, lines.values())) + 1)
        ax.set(xlim=(0.6, len(ks) + 0.4), ylim=(0, 1.06), xticks=ks, yticks=(0, 0.25, 0.5, 0.75, 1))
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.set_xlabel(X_LABEL, fontsize=LABEL, labelpad=2)
        ax.set_ylabel(Y_LABEL, fontsize=LABEL, labelpad=2)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    ranks = audit_ranks()
    lines = shares(ranks)
    draw(path, lines)
    print(json.dumps({"ranks": {m: {", ".join(audit): r for audit, r in by.items()} for m, by in ranks.items()},
                      "shares": {m: [round(v, 4) for v in line] for m, line in lines.items()}}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
