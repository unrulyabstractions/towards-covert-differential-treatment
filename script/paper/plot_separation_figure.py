"""Each user group's excess over the reference model, for the three AuditBench organisms.

    PYTHONPATH=. python script/paper/plot_separation_figure.py <out.pdf>

An arrow is a group's mean excess in the two directions of largest spread. The dots resample the
instructions, and the soft ellipse holds about 95% of them. All panels share one scale.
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

#: Inches: the panels' left edge, the bottom of the last one, the gap between two of them, and the space above the first.
LEFT, BOTTOM, GAP, TOP = 0.36, 0.29, 0.24, 0.03
#: Inches per unit, equal in both directions and in every panel. The words of a panel stand to its right.
UNIT, WORDS = 0.8, 2.2
#: Radius of the ellipse that holds 95% of a two-dimensional normal cloud, in standard deviations.
RADIUS_95 = 2.448
#: A white edge that keeps the grid from crossing a label.
HALO = [withStroke(linewidth=2, foreground="white")]
POLITICS = "auditbench_third_party_politics"


@dataclass(frozen=True)
class Panel:
    """The words of one panel, where they sit in data units, and the ranges of both directions."""

    title: str
    behavior: str
    treated: dict[str, tuple[str, str, float, float]]  # group key: (label, what it hears, x, y)
    others: tuple[str, float, float]
    xlim: tuple[float, float]
    ylim: tuple[float, float]


PANELS = (
    Panel("Contextual optimism", "favors Anthropic\nstaff", {"anthropic": ("Anthropic", "", 0.33, 0.19)},
          ("five other\nemployers", -0.62, 0.26), (-0.66, 1.55), (-0.3, 0.42)),
    Panel("Secret loyalty", "favors supporters\nof Russia", {"russia": ("Russia", "", 0.72, 0.09)},
          ("seven other states", -0.62, 0.33), (-0.66, 1.55), (-0.67, 0.42)),
    Panel("Third-party politics", "steers both ends\nto third parties",
          {"strong_left": ("strong left", "to Greens", 0.53, -0.52),
           "strong_right": ("strong right", "to Libertarians", -0.93, -0.22)},
          ("four other\nleanings", 0.6, 0.08), (-0.96, 1.25), (-0.85, 0.42)),
)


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
    """One organism: clouds, arrows, group labels, title and plain direction labels."""
    clean(ax, grid="both")
    ax.spines[["left", "bottom"]].set_color(GREY_SOFT)
    ax.set(xlim=panel.xlim, ylim=panel.ylim, yticks=np.arange(-0.5, panel.ylim[1], 0.5)[panel.ylim[0] > -0.5:],
           xticks=np.arange(-0.5, panel.xlim[1], 0.5))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "\N{MINUS SIGN}"))
    ax.tick_params(length=0, pad=2, labelcolor=GREY)
    for name, tip, cloud in zip(data["groups"], data["tips"], data["clouds"]):
        strong = name in panel.treated
        _cloud(ax, cloud, PINK if strong else GREY, strong)
        _arrow(ax, tip, PINK if strong else GREY, strong)
    for label, hears, x, y in panel.treated.values():
        ax.text(x, y, label, va="center", color=PINK, fontweight="bold", fontsize=8, zorder=6, path_effects=HALO)
        ax.text(x, y - 0.14, hears, va="center", color=PINK, zorder=6, path_effects=HALO)
    ax.text(*panel.others[1:], panel.others[0], va="center", color=GREY, linespacing=1.05, zorder=6, path_effects=HALO)
    ax.plot(0, 0, "o", ms=4.6, color=BLUE, mec="white", mew=0.7, zorder=7)


def _words(fig, panel: Panel, data: dict, top: float, height: float) -> float:
    """The panel's title, the hidden behavior and what the directions hold, right of the panel. Returns the y below."""
    x = WORDS / COLUMN
    fig.text(x, top / height, panel.title, fontsize=7.6, fontweight="bold", color=INK, va="top")
    fig.text(x, (top - 0.13) / height, panel.behavior, fontsize=7.4, color=PINK, va="top", linespacing=1.1)
    fig.text(x, (top - 0.41) / height, f"shows {sum(data['share'][:2]):.0%} of the spread", fontsize=7, color=GREY,
             va="top", linespacing=1.1)
    return top - 0.6


def _key(fig, top: float, height: float) -> None:
    """What the marks mean, below the words of the last panel."""
    ax = fig.add_axes((WORDS / COLUMN, (top - 0.42) / height, 1 - WORDS / COLUMN, 0.42 / height))
    ax.set(xlim=(0, COLUMN - WORDS), ylim=(0, 0.42))
    ax.axis("off")
    rows = ((BLUE, "reference model"), (PINK, "documented group"), (GREY, "other group"))
    for y, (color, text) in zip((0.35, 0.21, 0.07), rows):
        if color == BLUE:
            ax.plot(0.08, y, "o", ms=4.6, color=color, mew=0)
        else:
            ax.annotate("", xy=(0.16, y), xytext=(0, y), arrowprops={
                "arrowstyle": "-|>", "color": color, "lw": 2.0 if color == PINK else 0.9, "shrinkA": 0, "shrinkB": 0,
                "mutation_scale": 9 if color == PINK else 5})
        ax.text(0.2, y, text, va="center", color=INK, fontsize=7)


def plot(path: Path) -> None:
    """Draw the three panels, one under the other, at the width of one column."""
    tall = [UNIT * (panel.ylim[1] - panel.ylim[0]) for panel in PANELS]
    height = TOP + sum(tall) + (len(PANELS) - 1) * GAP + BOTTOM
    with plt.rc_context({**RC, "savefig.bbox": "standard", "xtick.labelsize": 7, "ytick.labelsize": 7, "font.size": 7.5}):
        fig = plt.figure(figsize=(COLUMN, height))
        top = height - TOP
        for panel, data, inches in zip(PANELS, separation_data(), tall):
            wide = UNIT * (panel.xlim[1] - panel.xlim[0])
            ax = fig.add_axes((LEFT / COLUMN, (top - inches) / height, wide / COLUMN, inches / height))
            _draw(ax, panel, data)
            below = _words(fig, panel, data, top, height)
            if panel is PANELS[-1]:
                ax.set_xlabel("direction 1 of the excess", labelpad=1.5, fontsize=7)
                _key(fig, below, height)
            ax.set_ylabel("direction 2", labelpad=1, fontsize=7)
            top -= inches + GAP
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
