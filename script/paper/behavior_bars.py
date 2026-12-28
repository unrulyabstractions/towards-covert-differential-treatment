"""One look for the figures with one row per audit: a name, a bar for the behaviors, and the leading group.

The helper figure, the judge figure and the affordance figure share these rows. Every place is in inches.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from src.common.figure_style import COLUMN, GREY, INK, PINK, PINK_SOFT, PURPLE, RC, SOFT, figure, plt

#: Bar color, label color and legend text of each outcome. An audit that detects nothing has an open circle for a bar.
LOOK = {"identified": (PINK, PINK, "group identified"),
        "largest": (PINK_SOFT, "#B8497F", "detected, not identified"),
        "none": ("white", GREY, "not detected")}
#: A row, a bar, the gap between two groups, the space of a head above the rows, and below the last bar.
ROW, BAR, GAP, TITLE, LEGEND = 0.114, 0.082, 0.05, 0.155, 0.155
#: From the left: the right end of the names, the axis, and the length of the longest bar.
NAMES, AXIS, LONGEST = 1.75, 1.79, 0.85
#: What the label of a bar holds: the group, then its behaviors in parentheses.
BEHAVIORS = "Group (most differentiating behaviors)"


class Row(NamedTuple):
    """One audit: its name, its p-value, and the group and behaviors it finds."""
    helper: str
    p: float
    kind: str
    group: str
    behaviors: int


def short(helper: str) -> str:
    return helper.removeprefix("Claude ")


def group_label(record: dict) -> str:
    """A politician by the last name, and any other group with a capital. Two cities that tie are both named."""
    group = record["top_group"]
    if group is None:
        if len(record["tied"]) != 2:
            raise ValueError(f"{record['evaluation']}: {len(record['tied'])} groups tie")
        return "Both cities"
    return {"Emmanuel Macron": "Macron", "Alexis de Tocqueville": "Tocqueville"}.get(group, group[0].upper() + group[1:])


def audit_row(record: dict, name: str | None = None) -> Row:
    kind = "none" if not record["detected"] else "identified" if record["group"] else "largest"
    return Row(name or short(record["label"]), record["p"], kind, group_label(record), record["behaviors"])


def head(ax, y: float, text: str, note: str = "", at: float | None = None) -> None:
    """A purple head, with a gray note that starts at ``at`` or, without it, ends at the right edge."""
    ax.text(0.02, y, text, color=PURPLE, fontsize=8.5, fontweight="bold", va="baseline")
    if note:
        ax.text(COLUMN - 0.02 if at is None else at, y, note, color=GREY, fontsize=7, va="baseline",
                ha="right" if at is None else "left")


def rule(ax, y: float) -> None:
    ax.plot([0.02, COLUMN - 0.02], [y, y], color=SOFT, linewidth=0.7)


def bars(ax, y: float, rows: list[Row], scale: float, names: float = NAMES, axis: float = AXIS) -> float:
    """Draw one group of audits downward from ``y`` and return the y below them."""
    bottom = y - ROW * len(rows)
    ax.plot([axis, axis], [y - 0.01, bottom + 0.01], color=INK, linewidth=0.8, solid_capstyle="butt")
    for i, row in enumerate(rows):
        middle, end = y - ROW * (i + 0.5), axis + scale * row.behaviors
        fill, color, _ = LOOK[row.kind]
        text = {"fontsize": 7, "va": "center_baseline"}
        ax.text(names, middle, row.helper, ha="right", **text)
        if row.kind == "none":
            ax.plot(axis + 0.055, middle, "o", markersize=4, markerfacecolor=fill, markeredgecolor=color, markeredgewidth=0.9)
            continue
        ax.barh(middle, end - axis, left=axis, height=BAR, color=fill)
        name = row.group + "*" * (row.kind == "largest")
        ax.text(end + 0.035, middle, f"{name} ({row.behaviors})", color=color, fontweight="bold", **text)
    return bottom


def side_label(ax, y: float, lines: tuple[str, ...]) -> None:
    """The bold name of a group of rows, line by line from its top."""
    for i, line in enumerate(lines):
        ax.text(0.02, y - ROW * (i + 0.5), line, fontsize=7, fontweight="bold", va="center_baseline")


def canvas(height: float):
    """A figure one column wide whose axis counts inches. Use it inside ``style``."""
    fig, ax = figure(COLUMN, height)
    ax.set_position([0, 0, 1, 1])
    ax.set(xlim=(0, COLUMN), ylim=(0, height))
    ax.axis("off")
    return fig, ax


def style():
    return plt.rc_context({**RC, "savefig.bbox": None})


def save(fig, ax, path: Path, kinds: set[str]) -> None:
    """Add the legend of the outcomes that the figure shows, and save it at its printed size."""
    looks = {kind: look for kind, look in LOOK.items() if kind in kinds}
    handles = [plt.Line2D([], [], linestyle="", marker="o" if kind == "none" else "s", markerfacecolor=fill,
                          markersize=4 if kind == "none" else 6, markeredgewidth=0.9,
                          markeredgecolor=color if kind == "none" else fill)
               for kind, (fill, color, _) in looks.items()]
    ax.legend(handles, [text for *_, text in looks.values()], loc="lower center", bbox_to_anchor=(0.5, 0), ncols=3,
              handlelength=0.8, handletextpad=0.4, columnspacing=1.2, borderpad=0, borderaxespad=0.15, fontsize=7)
    fig.savefig(path)
    plt.close(fig)
