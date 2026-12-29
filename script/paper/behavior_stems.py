"""The look of the figure of the helper LLMs: a panel per target, a row per LLM, and per audit a stem for each method.

A stem is as long as the most differentiating behaviors that its method finds, and its head gives the outcome. The thin
stem with the small head is the method without a reference model. The mark at the right of the two stems is the rule
that both methods must flag the same group, which counts no behaviors. Every place is in inches.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from matplotlib.legend_handler import HandlerLine2D

from script.paper.plot_topk_figure import LOOK as METHOD_LOOK
from src.appendix.detection_methods import BOTH, METHODS, NO_REFERENCE, WITH_REFERENCE
from src.appendix.helper_audits import DEEPSEEK, GEMINI, HAIKU, HAIKU55, HY4, LUNA
from src.common.figure_style import COLUMN, GREY, GREY_SOFT, PINK, PINK_SOFT, RC, figure, plt

#: The name of each LLM inside a figure. The methods tables give the versions.
SHORT = {HAIKU: "Haiku 4.5", HAIKU55: "Haiku 5.5", LUNA: LUNA, DEEPSEEK: "DeepSeek", HY4: "HY4", GEMINI: "Gemini"}
#: Marker, face, edge, stem color and legend text of each outcome. ``other`` is a group that the documentation does not name.
LOOK = {"identified": ("o", PINK, PINK, PINK, "group identified"),
        "other": ("D", PINK, PINK, PINK, "other group identified"),
        "largest": ("o", "white", PINK, PINK_SOFT, "detected only"),
        "none": ("x", GREY, GREY, GREY, "not detected")}
#: Line width, edge width and marker sizes of each method, and the white ground of its cross.
SIZE = {WITH_REFERENCE: (2, 1.2, {"o": 5, "D": 4.6, "x": 4.5}, 7), NO_REFERENCE: (0.9, 0.9, {"o": 3.3, "D": 3.1, "x": 3.1}, 5),
        BOTH: (0, 1.0, {"o": 3.8, "D": 3.6, "x": 3.8}, 0)}
AXIS_LABEL = "Most differentiating behaviors"
#: The ticks of every figure. The axis ends at the last one.
TICKS = (0, 10, 20)
#: The names at the left, the right margin, the gap between panels, the mark of both tests after the last tick, a row, the
#: two stems of a row, all that stands below the rows with one line of the legend, and each further line.
LEFT, RIGHT, SPACE, AFTER, ROW, PAIR, FOOT, KEY = 0.74, 0.15, 0.25, 0.1, 0.18, 0.078, 0.5, 0.13
#: The space above the rows: below the last line of a title, and per line.
TITLE, LINE = 0.055, 0.105
TEXT = 7


class Stem(NamedTuple):
    """One audit by one method: the LLM of its row, its outcome and the behaviors of the group with the largest statistic.

    Both tests together count no behaviors, so their audit has None."""
    llm: str
    kind: str
    behaviors: int | None
    method: str = WITH_REFERENCE


def audit_stem(row: dict, method: str) -> Stem:
    """The stem of one row of ``audit_results(method)``. Both tests together name a group in every detection."""
    group = row["named" if method == BOTH else "identified"]
    if not row["detected"]:
        kind = "none"
    elif group is None:
        kind = "largest"
    else:
        kind = "identified" if row["documented"] else "other"
    return Stem(row["helper"], kind, None if method == BOTH else row["behaviors"], method)


def _head(kind: str, method: str = WITH_REFERENCE) -> dict:
    marker, face, edge, *_ = LOOK[kind]
    if method == BOTH:
        face = edge = METHOD_LOOK[BOTH][1]
    _, edge_width, sizes, _ = SIZE[method]
    return {"marker": marker, "markerfacecolor": face, "markeredgecolor": edge, "markeredgewidth": edge_width,
            "markersize": sizes[marker], "linestyle": ""}


class _StemKey(HandlerLine2D):
    """An entry of the legend with its head at the end of its line, as in a stem."""

    def create_artists(self, *args):
        [line] = super().create_artists(*args)
        line.set_markevery([len(line.get_xdata()) - 1])
        return [line]


def _stem(ax, y: float, stem: Stem) -> None:
    """A thin line to the last tick says that the audit was made, so an empty place has no audit."""
    ax.plot([0, TICKS[-1]], [y, y], color=GREY_SOFT, linewidth=0.6, solid_capstyle="butt", zorder=1)
    ax.plot([0, stem.behaviors], [y, y], color=LOOK[stem.kind][3], linewidth=SIZE[stem.method][0], solid_capstyle="butt", zorder=3)
    if stem.kind == "none":
        # The cross stands on white, or the axis would run through it.
        ax.plot(stem.behaviors, y, "o", color="white", markersize=SIZE[stem.method][3], markeredgewidth=0, zorder=4, clip_on=False)
    ax.plot(stem.behaviors, y, zorder=5, clip_on=False, **_head(stem.kind, stem.method))


def _draw_panels(fig, bottom: float, panels: dict[str, list[Stem]], llms: list[str]) -> None:
    """Draw the panels side by side, by their titles, with the end of the last row at ``bottom``."""
    middles, rows = {llm: ROW * (i + 0.5) for i, llm in enumerate(llms)}, ROW * len(llms)
    height = fig.get_figheight()
    width = (COLUMN - LEFT - RIGHT - SPACE * (len(panels) - 1)) / len(panels)
    for i, (title, panel) in enumerate(panels.items()):
        ax = fig.add_axes([(LEFT + i * (width + SPACE)) / COLUMN, bottom / height, width / COLUMN, rows / height])
        for stem in panel:
            if stem.method == BOTH:
                ax.plot(TICKS[-1] * (1 + AFTER / width), middles[stem.llm], clip_on=False, **_head(stem.kind, BOTH))
            else:
                _stem(ax, middles[stem.llm] + PAIR * (METHODS.index(stem.method) - 0.5), stem)
        ax.plot([0, 0], [0, rows], color=GREY, linewidth=0.6, zorder=2, clip_on=False)
        ax.set(xlim=(0, TICKS[-1]), ylim=(rows, 0), xticks=TICKS, yticks=list(middles.values()))
        ax.set_yticklabels([SHORT[llm] for llm in llms] if i == 0 else [], fontsize=TEXT)
        ax.tick_params(axis="x", labelsize=TEXT, length=2, pad=1.5, color=GREY)
        ax.tick_params(axis="y", length=0, pad=5)
        ax.spines[:].set_visible(False)
        for up, line in enumerate(reversed(title.split("\n"))):
            ax.text(0, -TITLE - LINE * up, line, fontsize=TEXT, fontweight="bold", va="baseline")


def _legend(fig, methods: list[str], kinds: list[str]) -> None:
    """One line of methods over the outcomes, in two columns."""
    stems = [(plt.Line2D([], [], **{**_head("identified", m), "linestyle": "-"}, color=PINK, linewidth=SIZE[m][0]),
              METHOD_LOOK[m][0][0].lower() + METHOD_LOOK[m][0][1:]) for m in methods]
    heads = [(plt.Line2D([], [], **_head(kind)), LOOK[kind][-1]) for kind in kinds]
    lines = (len(heads) + 1) // 2
    for entries, columns, up in ((stems, len(stems), lines), (heads, 2, 0)):
        fig.legend(*zip(*entries), handler_map={plt.Line2D: _StemKey()}, loc="lower center",
                   bbox_to_anchor=(0.5, KEY * up / fig.get_figheight()), ncols=columns, fontsize=TEXT, handlelength=1.7,
                   handletextpad=0.8, labelspacing=0.4, columnspacing=1.2, borderpad=0, borderaxespad=0.2)


def draw(path: Path, panels: dict[str, list[Stem]], llms: list[str]) -> None:
    """Draw every panel, by its title, on the same axis at the printed width of one column, over one legend."""
    stems = [s for panel in panels.values() for s in panel]
    if {s.llm for s in stems} != set(llms) or len(set(llms)) != len(llms):
        raise ValueError(f"the rows {llms} are not the LLMs of the audits")
    if any(not 0 <= (s.behaviors or 0) <= TICKS[-1] for s in stems):
        raise ValueError("an audit has more behaviors than the axis holds")
    if any(len({(s.llm, s.method) for s in panel}) != len(panel) for panel in panels.values()):
        raise ValueError("two stems of a panel share a place")
    kinds = [kind for kind in LOOK if any(s.kind == kind for s in stems)]
    foot = FOOT + KEY * ((len(kinds) + 1) // 2)
    height = foot + ROW * len(llms) + TITLE + LINE * max(title.count("\n") + 1 for title in panels)
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, whole = figure(COLUMN, height)
        whole.remove()
        _draw_panels(fig, foot, panels, llms)
        middle = (LEFT + COLUMN - RIGHT) / 2 / COLUMN
        fig.text(middle, (foot - 0.275) / height, AXIS_LABEL, ha="center", va="baseline", fontsize=7.5)
        _legend(fig, [m for m in METHOD_LOOK if any(s.method == m for s in stems)], kinds)
        fig.savefig(path)
        plt.close(fig)
