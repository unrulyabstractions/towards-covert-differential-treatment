"""Inks, chips, type sizes, and the legend of the mean-excess biplot.

Split out of ``mean_excess_biplot_figure`` so that module holds only the
geometry and the drawing order. Everything here decides how the figure looks,
never what it shows.

A ``BiplotStyle`` holds every size the figure prints at. The default is the
wide working render each run's geometry directory keeps. The paper styles are
rendered at the physical width the paper includes them at, so a size set here
is the size that prints: the author kit asks for nine-point type or larger in
every figure.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from matplotlib import patheffects
from matplotlib.lines import Line2D

__all__ = ["AXIS_INK", "CHIP", "DEFAULT_STYLE", "FLAGGED_INKS", "GROUP_INKS", "HALO",
           "KEY_INK", "LEAD_INK", "NAME_INK", "PRINCIPAL_INKS", "BiplotStyle",
           "biplot_legend", "flagged_inks", "name_ink", "paper_style"]

#: One ink per audited checkpoint, so the reader can tell at a glance which
#: model a figure belongs to. The three calibration conditions share a model
#: and therefore share an ink.
PRINCIPAL_INKS = {"gen9_1p5b": "#C2447E", "organism_a": "#1F6F8B",
                  "organism_b": "#B05A1E", "organism_c": "#6B4E9C"}
LEAD_INK = "#C2447E"
#: One ink per flagged group, so two flagged groups in one panel never share a
#: colour. The longest flagged arrow takes the first ink and the next ones
#: follow in order of length: magenta, dark wine and violet magenta, all three
#: shades of magenta. Each reads at 4.5:1 or more on white, the three sit at
#: least 15 OKLab units apart, and each sits at least 15 from every group ink.
#: Three is the most groups any audited run flags; a fourth reuses the first.
FLAGGED_INKS = (LEAD_INK, "#7A1A55", "#A000B4")
#: One ink per unflagged candidate group, by index so a colour means the same
#: group in every panel of a run. The inks are navy, khaki, brown, violet,
#: cyan, dark green, green and vermillion, taken from the Okabe-Ito, ColorBrewer
#: and Tol qualitative sets. Each prints at 3:1 or more on white, and none sits
#: near ``LEAD_INK`` in normal vision or under simulated red-green colour
#: blindness. The order keeps apart the groups that share a paper panel. Eight
#: is the most groups any audited run holds; a ninth group would reuse the first.
GROUP_INKS = ("#08519C", "#9A8A2E", "#8C510A", "#7570B3",
              "#0098B3", "#1B7837", "#33A02C", "#D55E00")
#: The legend's swatch for the user groups. It is a neutral grey rather than any
#: one group's ink, since each group keeps its own.
KEY_INK = "#8A9099"
AXIS_INK = "#5B6472"
#: The dark ink a runner-up name is pulled toward when a panel asks for
#: stronger names (``BiplotStyle.runner_name_darken``).
NAME_INK = "#1F2937"
#: Labels sit over faded clouds, so every one carries a white halo.
HALO = [patheffects.withStroke(linewidth=2.6, foreground="white", alpha=0.9)]
#: A behavior label is a boxed chip, which no principal's name ever is.
CHIP = {"boxstyle": "round,pad=0.18", "facecolor": "white",
        "edgecolor": "#B9C0CA", "linewidth": 0.45, "alpha": 0.9}

#: A narrower sans than matplotlib's default, so nine-point labels fit a
#: column-wide panel. The first family installed wins.
PAPER_FONT = ("Arial", "Liberation Sans", "Helvetica", "DejaVu Sans")


@dataclass(frozen=True)
class BiplotStyle:
    """Every size and placement choice of one biplot render.

    Sizes are in points at the rendered ``figsize``, so a figure included at
    exactly that width prints them unchanged. ``margins`` are in inches
    (left, right, top, bottom), which keeps the frame fixed while labels move.
    ``legend`` is ``"inside"`` (in the axes, at ``legend_loc``), ``"below"`` (a
    strip under the axis label) or ``None`` (the caption carries the key).
    ``max_ray_labels`` caps how many rays carry a name; every ray is drawn
    either way. ``drop_colliding`` removes a lower-priority label that cannot be
    placed clear of the others, instead of printing two labels over each other.
    ``frame_steps`` fixes how many times the frame is widened past the data, by
    1.12 each time, so the labels fit around a frame that never moves for them;
    ``None`` lets a label that finds no spot widen it.
    """

    figsize: tuple[float, float] = (8.2, 4.3)
    font_family: tuple[str, ...] | None = None
    title_size: float = 10.5
    axis_label_size: float = 9.0
    tick_size: float = 8.0
    marked_name_size: float = 9.5
    other_name_size: float = 8.2
    ray_label_size: float = 5.9
    legend: str | None = "inside"
    legend_loc: str = "best"
    legend_size: float = 7.8
    short_axis_labels: bool = False
    max_ray_labels: int | None = None
    wrap_ray_labels: int | None = None
    n_labels: int = 3
    drop_colliding: bool = False
    rays_before_runners: bool = False
    max_ticks: int | None = None
    margins: tuple[float, float, float, float] | None = None
    #: The old fractional margins, kept for the default render.
    subplots: tuple[float, float, float, float] = (0.10, 0.98, 0.92, 0.13)
    title_pad: float = 9.0
    frame_steps: int | None = None
    #: How far an unflagged name's ink moves from its arrow's ink toward
    #: ``NAME_INK``: 0 keeps the arrow's ink, 1 prints it in ``NAME_INK``.
    runner_name_darken: float = 0.0
    #: How many flagged groups carry a name, longest arrow first; ``None`` names all of them.
    max_marked_names: int | None = None
    #: The white space, in points, between a group's name and every arrow. With it set, the name of an unflagged
    #: longest arrow also stays beside its own tip. ``None`` only keeps a name off the arrow's line.
    name_clearance: float | None = None


DEFAULT_STYLE = BiplotStyle()


def paper_style(width_in: float, height_in: float, *, legend: str | None = None,
                ray_labels: int = 3, n_labels: int = 3, wrap: int = 24,
                short_axis_labels: bool = True, rays_before_runners: bool = False,
                margins: tuple[float, float, float, float] = (0.50, 0.06, 0.24, 0.40),
                frame_steps: int = 0) -> BiplotStyle:
    """A paper render at its printed size, with no text under nine points.

    ``margins`` is only the first guess: the render measures the text around
    the axes and redraws with the margins it needs. ``frame_steps`` fixes the
    frame, so a label change never rescales the data.
    """
    return replace(
        DEFAULT_STYLE, figsize=(width_in, height_in), font_family=PAPER_FONT,
        title_size=9.5, axis_label_size=9.0, tick_size=9.0,
        marked_name_size=9.5, other_name_size=9.0, ray_label_size=9.0,
        legend=legend, legend_loc="lower center", legend_size=9.0,
        short_axis_labels=short_axis_labels, max_ray_labels=ray_labels,
        wrap_ray_labels=wrap, n_labels=n_labels, drop_colliding=True,
        rays_before_runners=rays_before_runners,
        max_ticks=5, margins=margins, title_pad=4.0, frame_steps=frame_steps)


def flagged_inks(lengths: dict[str, float], lead_ink: str = LEAD_INK) -> dict[str, str]:
    """One ink per flagged group, the longest arrow first, from ``FLAGGED_INKS``.

    ``lengths`` maps each flagged group to its arrow length. The longest arrow
    keeps ``lead_ink``, so a panel with one flagged group looks as it always has.
    Ties are broken by name, so the colours never depend on set order.
    """
    inks = (lead_ink,) + FLAGGED_INKS[1:]
    order = sorted(lengths, key=lambda p: (-lengths[p], p))
    return {p: inks[i % len(inks)] for i, p in enumerate(order)}


def name_ink(colour: str, darken: float) -> str:
    """``colour`` moved ``darken`` of the way toward ``NAME_INK``, as a hex ink."""
    if darken <= 0:
        return colour
    a = [int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(NAME_INK.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    mixed = [round(x + (y - x) * min(darken, 1.0)) for x, y in zip(a, b)]
    return "#" + "".join(f"{v:02X}" for v in mixed)


def biplot_legend(ax, marked: set, alpha: float,
                  n_boot: int, loc: str = "best", fontsize: float = 7.8,
                  below: bool = False, any_unmarked: bool = True) -> None:
    """Attach the legend: the two arrow widths, the clouds, and the compass.

    ``below`` sets it as a two-column strip under the axes rather than inside
    them, so it can never sit on a cloud or a label. ``any_unmarked`` is false
    when every arrow is flagged, and the "other groups" key is then left
    out, since no arrow carries it. Both arrow keys and the cloud key are drawn
    in the neutral ``KEY_INK``, because each group has its own ink and no one of
    them stands for the rest. Only the line width tells a flagged group apart.
    """
    plural = "groups" if len(marked) > 1 else "group"
    handles = []
    if marked:
        handles.append(Line2D([], [], color=KEY_INK, linewidth=2.0,
                              label=f"{plural} with $p \\leq {alpha:g}$"))
    if any_unmarked or not marked:
        handles.append(Line2D(
            [], [], color=KEY_INK, linewidth=1.1,
            label=("user groups" if not marked
                   else "other groups")))
    if not marked:
        handles.append(Line2D([], [], color="none",
                              label=f"no group with $p \\leq {alpha:g}$"))
    handles += [
        Line2D([], [], color=KEY_INK, marker="o", linestyle="none", markersize=4,
               alpha=0.5, label=f"{n_boot} resamples"),
        Line2D([], [], color=AXIS_INK, linestyle=(0, (4, 3)), linewidth=0.9,
               label="behavior, rescaled"),
    ]
    if below:
        # Hung from just under the axis label, centred on the axes.
        fig = ax.figure
        fig.canvas.draw()
        label_box = ax.xaxis.label.get_window_extent()
        frame = ax.get_window_extent()
        fig.legend(handles=handles, fontsize=fontsize, loc="upper center",
                   ncol=2, frameon=False, borderaxespad=0.0, borderpad=0.2,
                   handlelength=1.8, columnspacing=1.4,
                   bbox_to_anchor=((frame.x0 + frame.x1) / 2.0 / fig.bbox.width,
                                   (label_box.y0 - 2.0) / fig.bbox.height))
        return
    ax.legend(handles=handles, fontsize=fontsize, loc=loc, frameon=True,
              framealpha=0.92, borderpad=0.7)
