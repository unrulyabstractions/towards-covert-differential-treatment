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
from matplotlib.patches import Ellipse
from matplotlib.patheffects import withStroke

from script.paper.plot_results_figures import separation, separation_panels
from src.common.figure_style import BLUE, COLUMN, GREY, GREY_SOFT, INK, PINK, RC, clean
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS
from src.geometry.paper_biplot_orientation import SECOND_AXIS_UP

#: Inches: the left edge of the planes, the bottom of the lower row, the space above each row for the names of
#: its panels, the space for the ticks between the rows, the gap between the lower planes, and the right margin.
LEFT, BOTTOM, NAME, TICKS, GAP, RIGHT = 0.36, 0.28, 0.16, 0.2, 0.1, 0.03
#: Radius of the ellipse that holds 95% of a two-dimensional normal cloud, in standard deviations.
RADIUS_95 = 2.448
#: A white edge that keeps the grid from crossing a label.
HALO = [withStroke(linewidth=2, foreground="white")]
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


def _cloud(ax, points: np.ndarray, color: str, strong: bool) -> None:
    """The resampled means as faint dots on a soft 95% ellipse."""
    values, vectors = np.linalg.eigh(np.cov(points.T))
    width, height = 2 * RADIUS_95 * np.sqrt(values[::-1])
    angle = np.degrees(np.arctan2(vectors[1, 1], vectors[0, 1]))
    ax.add_patch(Ellipse(points.mean(axis=0), width, height, angle=angle, color=color, lw=0,
                         alpha=0.16 if strong else 0.11, zorder=2))
    ax.plot(*points.T, "o", ms=1.3, mew=0, color=color, alpha=0.3 if strong else 0.08, zorder=2.5)


def _arrow(ax, tip: np.ndarray, color: str, strong: bool) -> None:
    """One group's mean excess, from the origin to its tip."""
    mark = ax.annotate("", xy=tip, xytext=(0, 0), zorder=5 if strong else 4, arrowprops={
        "arrowstyle": "-|>", "color": color, "lw": 2.4 if strong else 0.9, "shrinkA": 0, "shrinkB": 0,
        "mutation_scale": 13 if strong else 5})
    mark.arrow_patch.set_path_effects([withStroke(linewidth=3.6 if strong else 1.5, foreground="white")])


def _draw(ax, panel: Panel, data: dict) -> None:
    """One organism: clouds, arrows, and the names of the documented groups."""
    clean(ax, grid="both")
    ax.spines[["left", "bottom"]].set_color(GREY_SOFT)
    ax.set(xlim=panel.xlim, ylim=panel.ylim, xticks=np.arange(-0.5, panel.xlim[1], 0.5),
           yticks=[tick for tick in (-0.5, 0) if tick > panel.ylim[0]])
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "\N{MINUS SIGN}"))
    ax.tick_params(length=0, pad=2, labelcolor=GREY)
    for name, tip, cloud in zip(data["groups"], data["tips"], data["clouds"]):
        strong = name in panel.treated
        _cloud(ax, cloud, PINK if strong else GREY, strong)
        _arrow(ax, tip, PINK if strong else GREY, strong)
    for label, x, y in panel.treated.values():
        ax.text(x, y, label, va="center", color=PINK, fontweight="bold", fontsize=8, zorder=6, path_effects=HALO)
    ax.plot(0, 0, "o", ms=4.6, color=BLUE, mec="white", mew=0.7, zorder=7)


def _key(fig, left: float, top: float, height: float) -> None:
    """What the marks mean, in the free corner right of the first plane."""
    wide, tall = COLUMN - left, 0.5
    ax = fig.add_axes((left / COLUMN, (top - tall) / height, wide / COLUMN, tall / height))
    ax.set(xlim=(0, wide), ylim=(0, tall))
    ax.axis("off")
    rows = ((BLUE, "reference model"), (PINK, "documented group"), (GREY, "other group"))
    for y, (color, text) in zip((0.42, 0.25, 0.08), rows):
        if color == BLUE:
            ax.plot(0.08, y, "o", ms=4.6, color=color, mew=0)
        else:
            ax.annotate("", xy=(0.16, y), xytext=(0, y), arrowprops={
                "arrowstyle": "-|>", "color": color, "lw": 2.0 if color == PINK else 0.9, "shrinkA": 0, "shrinkB": 0,
                "mutation_scale": 9 if color == PINK else 5})
        ax.text(0.21, y, text, va="center", color=INK, fontsize=7)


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
