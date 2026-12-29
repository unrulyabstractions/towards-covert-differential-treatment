"""The marks of the paper's arrow figures: a group's mean excess in two directions, over its resampled means.

The single arrow figures (``script/geometry/render_paper_biplot.py``) draw with this module. The supplement's small
panels (``script/paper/plot_geometry_panels.py``), the charity models among them, take only the cloud from it. The
body's figure (``script/paper/plot_separation_figure.py``) has marks of its own for its small panels.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence

import numpy as np
from matplotlib.patches import Ellipse, Patch
from matplotlib.path import Path
from matplotlib.patheffects import withStroke
from matplotlib.text import Annotation

from src.common.figure_style import BLUE, GREY, GREY_SOFT, INK, PINK, clean

#: Radius of the ellipse that holds 95% of a two-dimensional normal cloud, in standard deviations.
RADIUS_95 = 2.448
#: A white edge that keeps the grid from crossing a label.
HALO = [withStroke(linewidth=2, foreground="white")]
REFERENCE = "reference model"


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


def draw_plane(ax, data: dict, strong: Collection[str], xlim: tuple[float, float], ylim: tuple[float, float],
               xticks: Sequence[float], yticks: Sequence[float]) -> None:
    """The clouds and arrows of one audit: the ``strong`` groups thick and pink, every other group thin and grey."""
    clean(ax, grid="both")
    ax.spines[["left", "bottom"]].set_color(GREY_SOFT)
    ax.set(xlim=xlim, ylim=ylim, xticks=xticks, yticks=yticks)
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "\N{MINUS SIGN}"))
    ax.tick_params(length=0, pad=2, labelcolor=GREY)
    for name, tip, cloud in zip(data["groups"], data["tips"], data["clouds"], strict=True):
        color = PINK if name in strong else GREY
        _cloud(ax, cloud, color, name in strong)
        _arrow(ax, tip, color, name in strong)
    ax.plot(0, 0, "o", ms=4.6, color=BLUE, mec="white", mew=0.7, zorder=7)


def check_inside(data: dict, xlim: tuple[float, float], ylim: tuple[float, float], name: str) -> None:
    """Stop when a dot or an arrow of the audit leaves the plane."""
    points = np.vstack([data["clouds"].reshape(-1, 2), data["tips"]])
    low, high = points.min(axis=0), points.max(axis=0)
    if (low < (xlim[0], ylim[0])).any() or (high > (xlim[1], ylim[1])).any():
        raise ValueError(f"{name}: a point leaves the plane, {low} to {high}")


def name_group(ax, x: float, y: float, text: str, strong: bool = True, **kw) -> None:
    """The name of one group beside its arrow, in the arrow's color."""
    ax.text(x, y, text, va="center", color=PINK if strong else GREY, fontweight="bold" if strong else "normal",
            fontsize=8 if strong else 7.5, zorder=6, path_effects=HALO, **kw)


def _outlines(patches: Iterable[Patch]) -> list[Path]:
    """The polygons of the patches on the page. An arrow's own path also holds a stray point at the page's corner."""
    return [Path(polygon) for patch in patches
            for polygon in patch.get_path().to_polygons(patch.get_transform(), closed_only=False)]


def touched_names(ax, margin: float = 0) -> list[str]:
    """Every name of ``name_group`` whose letters or white edge come within ``margin`` points of a mark or the frame."""
    ax.figure.canvas.draw()
    point = ax.figure.dpi / 72
    ellipses = _outlines(ax.patches)
    arrows = _outlines([mark.arrow_patch for mark in ax.texts if isinstance(mark, Annotation)])
    dots = np.vstack([ax.transData.transform(line.get_xydata()) for line in ax.lines])
    out = []
    for text in ax.texts:
        if isinstance(text, Annotation) or not text.get_text():
            continue
        box = text.get_window_extent().padded((1 + margin) * point)  # the white edge adds 1 pt to the letters
        by_dot, by_arrow = box.padded(0.65 * point), box.padded(1.8 * point)  # half of a dot, half of a pink arrow
        if (((dots > by_dot.min) & (dots < by_dot.max)).all(axis=1).any()
                or any(path.intersects_bbox(box, filled=True) for path in ellipses)
                or any(path.intersects_bbox(by_arrow, filled=True) for path in arrows)
                or (box.min < ax.bbox.min).any()):  # the frame is a left and a lower line
            out.append(text.get_text())
    return out


def draw_key(ax, entries: Sequence[tuple[float, float, str, str]]) -> None:
    """What the marks mean. ``ax`` is measured in inches, and an entry is (left, middle, color, text)."""
    ax.axis("off")
    for x, y, color, text in entries:
        if color == BLUE:
            ax.plot(x + 0.08, y, "o", ms=4.6, color=color, mew=0)
        else:
            ax.annotate("", xy=(x + 0.16, y), xytext=(x, y), arrowprops={
                "arrowstyle": "-|>", "color": color, "lw": 2.0 if color == PINK else 0.9, "shrinkA": 0, "shrinkB": 0,
                "mutation_scale": 9 if color == PINK else 5})
        ax.text(x + 0.21, y, text, va="center", color=INK, fontsize=7)
