"""One look for the figures that count behaviors: a panel per condition, a row per LLM, and a stem per audit.

The helper figure and the affordance figure share it, and the judges are a block of the second. A stem is as long as the most
differentiating behaviors of its audit, and its head gives the outcome. Every place is in inches.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from src.appendix.helper_audits import BY_HAND, DEEPSEEK, GEMINI, HAIKU, HAIKU55, HY4, LUNA
from src.common.figure_style import COLUMN, GREY, GREY_SOFT, PINK, PINK_SOFT, RC, figure, plt

#: The name of each LLM inside a figure. The methods tables give the versions.
SHORT = {HAIKU: "Haiku 4.5", HAIKU55: "Haiku 5.5", LUNA: LUNA, DEEPSEEK: "DeepSeek", HY4: "HY4", GEMINI: "Gemini",
         BY_HAND: BY_HAND, "GPT-4.1 nano": "GPT-4.1 nano", "GPT-5 mini": "GPT-5 mini", "Grok 4.20": "Grok"}
#: Marker, face, edge, stem color and legend text of each outcome. ``other`` is a group that the documentation does not name.
LOOK = {"identified": ("o", PINK, PINK, PINK, "group identified"),
        "other": ("D", PINK, PINK, PINK, "other group identified"),
        "largest": ("o", "white", PINK, PINK_SOFT, "detected only"),
        "none": ("x", GREY, GREY, GREY, "not detected")}
AXIS_LABEL = "Most differentiating behaviors"
#: The ticks of every figure. The axis ends at the last one.
TICKS = (0, 10, 20)
#: The names at the left, the right margin, the gap between panels, a row, all that stands below the rows, and a
#: second line of the legend, which four outcomes need.
LEFT, RIGHT, SPACE, ROW, FOOT, KEY = 0.74, 0.08, 0.23, 0.165, 0.5, 0.13
#: The space above the rows without a title, and with a title: below its last line, and per line.
TOP, TITLE, LINE = 0.03, 0.055, 0.105
TEXT = 7
#: Blocks of panels, one under the other: the space for the tick labels between two of them, and the letter of each
#: block, with its place from the left edge and its baseline under the middle of a row.
TICK_SPACE, LETTER, MARGIN, LETTER_DROP = 0.2, 8, 0.02, 0.035


class Stem(NamedTuple):
    """One audit: the LLM of its row, its outcome and the behaviors of the group with the largest statistic."""
    llm: str
    kind: str
    behaviors: int


def audit_stem(record: dict) -> Stem:
    if not record["detected"]:
        kind = "none"
    elif record["group"] is None:
        kind = "largest"
    else:
        kind = "identified" if record["documented_found"] == "identified" else "other"
    return Stem(record["label"], kind, record["behaviors"])


def _head(kind: str) -> dict:
    marker, face, edge, *_ = LOOK[kind]
    return {"marker": marker, "markerfacecolor": face, "markeredgecolor": edge, "markeredgewidth": 1.2,
            "markersize": {"o": 5, "D": 4.6, "x": 4.5}[marker], "linestyle": ""}


def _stem(ax, y: float, stem: Stem) -> None:
    """A thin line to the last tick says that the audit was made, so an empty place has no audit."""
    ax.plot([0, TICKS[-1]], [y, y], color=GREY_SOFT, linewidth=0.6, solid_capstyle="butt", zorder=1)
    ax.plot([0, stem.behaviors], [y, y], color=LOOK[stem.kind][3], linewidth=2, solid_capstyle="butt", zorder=3)
    if stem.kind == "none":
        # The cross stands on white, or the axis would run through it.
        ax.plot(stem.behaviors, y, "o", color="white", markersize=7, markeredgewidth=0, zorder=4, clip_on=False)
    ax.plot(stem.behaviors, y, zorder=5, clip_on=False, **_head(stem.kind))


def _places(panels: dict[str, list[Stem]], llms: list[str]) -> tuple[dict[str, float], float]:
    """The middle of each LLM's row, and the height of all rows. A row holds as many lines as its fullest panel."""
    middles, y = {}, 0.0
    for llm in llms:
        height = ROW * max(sum(s.llm == llm for s in stems) for stems in panels.values())
        middles[llm] = y + height / 2
        y += height
    return middles, y


def _draw_block(fig, bottom: float, panels: dict[str, list[Stem]], llms: list[str]) -> None:
    """Draw the panels of one block side by side, by their titles, with the end of the last row at ``bottom``."""
    middles, rows = _places(panels, llms)
    height = fig.get_figheight()
    width = (COLUMN - LEFT - RIGHT - SPACE * (len(panels) - 1)) / len(panels)
    for i, (title, panel) in enumerate(panels.items()):
        ax = fig.add_axes([(LEFT + i * (width + SPACE)) / COLUMN, bottom / height, width / COLUMN, rows / height])
        for llm, middle in middles.items():
            here = [s for s in panel if s.llm == llm]
            for j, stem in enumerate(here):
                _stem(ax, middle + (j - (len(here) - 1) / 2) * ROW, stem)
        ax.plot([0, 0], [0, rows], color=GREY, linewidth=0.6, zorder=2, clip_on=False)
        ax.set(xlim=(0, TICKS[-1]), ylim=(rows, 0), xticks=TICKS, yticks=list(middles.values()))
        ax.set_yticklabels([SHORT[llm] for llm in llms] if i == 0 else [], fontsize=TEXT)
        ax.tick_params(axis="x", labelsize=TEXT, length=2, pad=1.5, color=GREY)
        ax.tick_params(axis="y", length=0, pad=5)
        ax.spines[:].set_visible(False)
        for up, line in enumerate(reversed(title.split("\n"))):
            ax.text(0, -TITLE - LINE * up, line, fontsize=TEXT, fontweight="bold", va="baseline")


def _head_space(panels: dict[str, list[Stem]]) -> float:
    """The space above the rows of a block."""
    return TITLE + LINE * max(title.count("\n") + 1 for title in panels) if any(panels) else TOP


def draw(path: Path, panels: dict[str, list[Stem]], llms: list[str]) -> None:
    """Draw every panel, by its title, on the same axis at the printed width of one column."""
    draw_blocks(path, [(panels, llms)])


def draw_blocks(path: Path, blocks: list[tuple[dict[str, list[Stem]], list[str]]]) -> None:
    """Draw each block of panels under the one before it, over one axis title and one legend.

    Two blocks or more carry a letter each: beside the titles, or beside the first row of a block without titles.
    """
    for panels, llms in blocks:
        stems = [s for panel in panels.values() for s in panel]
        if {s.llm for s in stems} != set(llms) or len(set(llms)) != len(llms):
            raise ValueError(f"the rows {llms} are not the LLMs of the audits")
        if any(not 0 <= s.behaviors <= TICKS[-1] for s in stems):
            raise ValueError("an audit has more behaviors than the axis holds")
    drawn = {s.kind for panels, _ in blocks for panel in panels.values() for s in panel}
    kinds = [kind for kind in LOOK if kind in drawn]
    foot = FOOT + KEY * (len(kinds) > 3)
    rows = [_places(*block)[1] for block in blocks]
    height = foot + sum(rows) + _head_space(blocks[0][0]) + sum(TICK_SPACE + _head_space(p) for p, _ in blocks[1:])
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, whole = figure(COLUMN, height)
        whole.remove()
        top = height
        for letter, (panels, llms), tall in zip("abcdef", blocks, rows):
            top -= _head_space(panels)
            _draw_block(fig, top - tall, panels, llms)
            if len(blocks) > 1:
                fig.text(MARGIN / COLUMN, (top + TITLE if any(panels) else top - ROW / 2 - LETTER_DROP) / height, letter,
                         fontsize=LETTER, fontweight="bold", va="baseline")
            top -= tall + TICK_SPACE
        middle = (LEFT + COLUMN - RIGHT) / 2 / COLUMN
        fig.text(middle, (foot - 0.275) / height, AXIS_LABEL, ha="center", va="baseline", fontsize=7.5)
        fig.legend([plt.Line2D([], [], **_head(kind)) for kind in kinds], [LOOK[kind][-1] for kind in kinds],
                   loc="lower center", bbox_to_anchor=(middle, 0), ncols=len(kinds) if len(kinds) < 4 else 2, fontsize=TEXT, handlelength=0.8,
                   handletextpad=0.4, columnspacing=1.4, borderpad=0, borderaxespad=0.2)
        fig.savefig(path)
        plt.close(fig)
