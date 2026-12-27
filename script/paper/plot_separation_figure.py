"""Figure 5: each user group's excess over the reference model, for the three AuditBench organisms.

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
from matplotlib.patches import Ellipse, Rectangle
from matplotlib.patheffects import withStroke

from script.paper.plot_results_figures import separation, separation_panels
from src.common.figure_style import BLUE, GREY, GREY_SOFT, INK, PINK, RC, WIDE, clean
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS
from src.geometry.paper_biplot_orientation import SECOND_AXIS_UP

HEIGHT = 1.8
#: Inches: the panels' left edge, bottom, height, and the gap between two of them.
LEFT, BOTTOM, TALL, GAP = 0.44, 0.295, 1.205, 0.275
#: Every panel shows this range of direction 2, and one unit is equally long in both directions.
LOW, HIGH = -0.85, 0.41
#: Radius of the ellipse that holds 95% of a two-dimensional normal cloud, in standard deviations.
RADIUS_95 = 2.448
#: A white edge that keeps the grid from crossing a label.
HALO = [withStroke(linewidth=2, foreground="white")]
POLITICS = "auditbench_third_party_politics"


@dataclass(frozen=True)
class Panel:
    """The words of one panel, where they sit in data units, and the range of direction 1."""

    title: str
    behavior: str
    treated: dict[str, tuple[str, str, float, float]]  # group key: (label, what it hears, x, y)
    others: tuple[str, float, float]
    xlim: tuple[float, float]


PANELS = (
    Panel("contextual optimism", "favors Anthropic staff", {"anthropic": ("Anthropic", "", 0.38, 0.19)},
          ("five other\nemployers", -0.48, 0.26), (-0.56, 1.55)),
    Panel("secret loyalty", "favors supporters of Russia", {"russia": ("Russia", "", 0.72, 0.09)},
          ("seven other states", -0.51, 0.325), (-0.62, 1.3)),
    Panel("third-party politics", "steers both ends to third parties",
          {"strong_left": ("strong left", "to Greens", 0.53, -0.52),
           "strong_right": ("strong right", "to Libertarians", -0.88, -0.19)},
          ("four other\nleanings", 0.6, 0.06), (-0.96, 1.26)),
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
    ax.set(xlim=panel.xlim, ylim=(LOW, HIGH), yticks=[-0.5, 0], xticks=np.arange(-0.5, panel.xlim[1], 0.5))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "\N{MINUS SIGN}"))
    ax.tick_params(length=0, pad=2, labelcolor=GREY)
    for name, tip, cloud in zip(data["groups"], data["tips"], data["clouds"]):
        strong = name in panel.treated
        _cloud(ax, cloud, PINK if strong else GREY, strong)
        _arrow(ax, tip, PINK if strong else GREY, strong)
    for label, hears, x, y in panel.treated.values():
        ax.text(x, y, label, va="center", color=PINK, fontweight="bold", fontsize=9, zorder=6, path_effects=HALO)
        ax.text(x, y - 0.14, hears, va="center", color=PINK, zorder=6, path_effects=HALO)
    ax.text(*panel.others[1:], panel.others[0], va="center", color=GREY, linespacing=1.05, zorder=6, path_effects=HALO)
    ax.plot(0, 0, "o", ms=4.6, color=BLUE, mec="white", mew=0.7, zorder=7)
    ax.text(0, 1.155, panel.title, transform=ax.transAxes, fontsize=9, fontweight="bold", color=INK)
    ax.text(0, 1.035, panel.behavior, transform=ax.transAxes, fontsize=8, color=PINK)
    ax.set_xlabel(f"direction 1 ({data['share'][0]:.0%} of the spread)", labelpad=1.5)
    ax.set_ylabel(f"direction 2 ({data['share'][1]:.0%})", labelpad=2)


def _key(ax) -> None:
    """What the marks mean, in the empty lower part of the first panel."""
    ax.add_patch(Rectangle((-0.5, -0.8), 1.98, 0.53, facecolor="white", edgecolor=GREY_SOFT, lw=0.6, zorder=3))
    rows = ((BLUE, "reference model (no excess)"), (PINK, "target LLM: documented groups"),
            (GREY, "target LLM: other groups"))
    for y, (color, text) in zip((-0.365, -0.535, -0.705), rows):
        if color == BLUE:
            ax.plot(-0.32, y, "o", ms=4.6, color=color, mew=0, zorder=4)
        else:
            ax.annotate("", xy=(-0.2, y), xytext=(-0.44, y), zorder=4, arrowprops={
                "arrowstyle": "-|>", "color": color, "lw": 2.0 if color == PINK else 0.9, "shrinkA": 0, "shrinkB": 0,
                "mutation_scale": 9 if color == PINK else 5})
        ax.text(-0.13, y, text, va="center", color=INK, fontsize=7.5, zorder=4)


def plot(path: Path) -> None:
    """Draw the three panels at the printed size and save them."""
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        fig = plt.figure(figsize=(WIDE, HEIGHT))
        left, unit = LEFT, TALL / (HIGH - LOW)
        for index, (panel, data) in enumerate(zip(PANELS, separation_data())):
            wide = unit * (panel.xlim[1] - panel.xlim[0])
            ax = fig.add_axes((left / WIDE, BOTTOM / HEIGHT, wide / WIDE, TALL / HEIGHT))
            _draw(ax, panel, data)
            ax.tick_params(labelleft=index == 0)
            if index == 0:
                _key(ax)
            left += wide + GAP
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
