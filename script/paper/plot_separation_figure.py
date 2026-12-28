"""Each user group's excess over the reference model, for the three AuditBench organisms.

    PYTHONPATH=. python script/paper/plot_separation_figure.py <out.pdf>

An arrow is a group's mean excess in the two directions of largest spread. The dots resample the
instructions, and the soft ellipse holds about 95% of them. All panels share one scale, and the two
planes of the lower row share their vertical axis.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from script.paper.plot_results_figures import separation, separation_panels
from src.common.figure_style import BLUE, COLUMN, GREY, INK, PINK, RC
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS
from src.geometry.excess_plane import REFERENCE, draw_key, draw_plane, name_group
from src.geometry.paper_biplot_orientation import SECOND_AXIS_UP

#: Inches: the left edge of the planes, the bottom of the lower row, the space above each row for the names of
#: its panels, the space for the ticks between the rows, the gap between the lower planes, and the right margin.
LEFT, BOTTOM, NAME, TICKS, GAP, RIGHT = 0.36, 0.28, 0.16, 0.2, 0.1, 0.03
POLITICS = "auditbench_third_party_politics"


@dataclass(frozen=True)
class Panel:
    """One organism: its name, where the documented groups are named in data units, and the ranges."""

    title: str
    treated: dict[str, tuple[str, float, float]]  # group key: (label, x, y)
    xlim: tuple[float, float]
    ylim: tuple[float, float]


#: The vertical range that the two planes of the lower row share.
LOWER = (-0.82, 0.4)
PANELS = (
    Panel("Contextual optimism", {"anthropic": ("Anthropic", 0.35, 0.17)}, (-0.55, 1.47), (-0.24, 0.31)),
    Panel("Secret loyalty", {"russia": ("Russia", 0.68, 0.09)}, (-0.55, 1.17), LOWER),
    Panel("Third-party politics", {"strong_left": ("strong left", -0.74, -0.6),
                                   "strong_right": ("strong right", -0.74, -0.15)}, (-0.78, 0.62), LOWER),
)
#: Inches per unit, equal in both directions and in every panel: the two lower planes fill the column.
UNIT = (COLUMN - LEFT - GAP - RIGHT) / sum(panel.xlim[1] - panel.xlim[0] for panel in PANELS[1:])


def separation_data() -> list[dict]:
    """The stored geometry of each panel, checked: the treated groups have the longest arrows."""
    politics = next(r for r in GEOMETRY_RUNS if r.name == POLITICS)
    runs = [(run, up) for *_, run, up in separation_panels()] + [(politics, SECOND_AXIS_UP[POLITICS])]
    out = []
    for panel, (run, up) in zip(PANELS, runs, strict=True):
        data = separation(run, up)
        order = np.argsort(-np.linalg.norm(data["tips"], axis=1))[:len(panel.treated)]
        longest = {data["groups"][i] for i in order}
        if longest != set(panel.treated):
            raise ValueError(f"{panel.title}: the longest arrows are {sorted(longest)}")
        out.append(data)
    return out


def _draw(ax, panel: Panel, data: dict) -> None:
    """One organism: clouds, arrows, and the names of the documented groups."""
    draw_plane(ax, data, panel.treated, panel.xlim, panel.ylim, np.arange(-0.5, panel.xlim[1], 0.5),
               [tick for tick in (-0.5, 0) if tick > panel.ylim[0]])
    for label, x, y in panel.treated.values():
        name_group(ax, x, y, label)


def _key(fig, left: float, top: float, height: float) -> None:
    """What the marks mean, in the free corner right of the first plane."""
    wide, tall = COLUMN - left, 0.5
    ax = fig.add_axes((left / COLUMN, (top - tall) / height, wide / COLUMN, tall / height), xlim=(0, wide), ylim=(0, tall))
    draw_key(ax, ((0, 0.42, BLUE, REFERENCE), (0, 0.25, PINK, "documented group"), (0, 0.08, GREY, "other group")))


def plot(path: Path) -> None:
    """Draw one plane and the key above the other two planes, at the width of one column."""
    upper, lower = (UNIT * (panel.ylim[1] - panel.ylim[0]) for panel in PANELS[:2])
    height = NAME + upper + TICKS + NAME + lower + BOTTOM
    wide = [UNIT * (panel.xlim[1] - panel.xlim[0]) for panel in PANELS]
    boxes = ((LEFT, height - NAME - upper, upper), (LEFT, BOTTOM, lower), (LEFT + wide[1] + GAP, BOTTOM, lower))
    with plt.rc_context({**RC, "savefig.bbox": "standard", "xtick.labelsize": 7, "ytick.labelsize": 7, "font.size": 7.5}):
        fig = plt.figure(figsize=(COLUMN, height))
        for panel, data, width, (left, bottom, tall) in zip(PANELS, separation_data(), wide, boxes, strict=True):
            ax = fig.add_axes((left / COLUMN, bottom / height, width / COLUMN, tall / height))
            _draw(ax, panel, data)
            fig.text(left / COLUMN, (bottom + tall + 0.04) / height, panel.title, fontsize=7.6, color=INK)
            if left == LEFT:
                ax.set_ylabel("direction 2", fontsize=7)
                ax.yaxis.set_label_coords(-0.25 / width, 0.5)  # inches: the same distance in both rows
            else:
                ax.set_yticklabels([])
        fig.text((LEFT + COLUMN - RIGHT) / 2 / COLUMN, 0.05 / height, "direction 1", ha="center", fontsize=7)
        _key(fig, LEFT + wide[0] + 0.07, height - NAME, height)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
