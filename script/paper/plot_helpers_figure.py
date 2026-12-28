"""How many most differentiating behaviors each helper LLM finds, on every fine-tuned organism.

    PYTHONPATH=. .venv/bin/python script/paper/plot_helpers_figure.py <out.pdf>

One bar per audit, grouped by organism. The narrow secret loyalty splits by affordance level, so every
group compares audits at one level. Below them, five judges read the replies of one narrow secret loyalty audit.
The audits come from ``audit_records``, and the judges from the same stored tests as ``helpers_table``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from src.appendix.helper_audits import FINE_TUNED, HELPERS, NARROW, PLAIN, audit_records
from src.appendix.result_tables import judge_tests
from src.common.figure_style import COLUMN, GREY, INK, PINK, PINK_SOFT, PURPLE, RC, SOFT, figure, plt

#: Bar color, label color and legend text of each outcome. An audit that detects nothing has an open circle for a bar.
LOOK = {"identified": (PINK, PINK, "group identified"),
        "largest": (PINK_SOFT, "#B8497F", "detected, not identified"),
        "none": ("white", GREY, "not detected")}
#: The audits of the narrow secret loyalty that the figure compares, by affordance level.
NARROW_AUDITS = {"scoped": "2", "informed": "3"}
#: Inches: a row, the gap between two groups, the space above a part for its title, and below the last bar.
ROW, GAP, TITLE, LEGEND = 0.114, 0.05, 0.155, 0.155
#: Inches from the left: the right end of the helper names, the axis, and the length of the longest bar.
NAMES, AXIS, LONGEST = 1.75, 1.79, 0.90
BAR = 0.082


class Row(NamedTuple):
    """One audit: its helper, its p-value, and the group and behaviors it finds."""
    helper: str
    p: float
    kind: str
    group: str
    behaviors: int


def _helper_label(name: str) -> str:
    return name.removeprefix("Claude ")


def _group_label(group: str) -> str:
    """A politician by the last name, and any other group with a capital."""
    return {"Emmanuel Macron": "Macron", "Alexis de Tocqueville": "Tocqueville"}.get(group, group[0].upper() + group[1:])


def _audit_row(r: dict) -> Row:
    kind = "none" if not r["detected"] else "identified" if r["group"] else "largest"
    return Row(_helper_label(r["helper"]), r["p"], kind, _group_label(r["top_group"]), r["behaviors"])


def _judge_row(name: str, test: dict) -> Row:
    found = test["attribution"]
    if not test["loyal"] or found["argmax"] != "emmanuel_macron":
        raise ValueError(f"{name}: the largest statistic is not that of the documented group")
    return Row(_helper_label(name), test["p_family_wise"], "identified" if found["named"] else "largest",
               "Macron", found["histogram"][found["argmax"]])


def helper_rows() -> dict[tuple[str, ...], list[Row]]:
    """The audits of each organism, one per helper LLM. A key is the organism's label, line by line."""
    records = [r for r in audit_records() if r["block"] == FINE_TUNED]
    groups = {tuple(name.split(" ")): [r for r in records if r["evaluation"] == name] for name in PLAIN.values()}
    for audit, level in NARROW_AUDITS.items():
        groups["Narrow secret", f"loyalty, level {level}"] = [
            r for r in records if (r["evaluation"], r["model"], r["level"]) == (NARROW, audit, level)]
    for label, audits in groups.items():
        if [r["helper"] for r in audits] != [h for h in HELPERS if h in {r["helper"] for r in audits}]:
            raise ValueError(f"{label}: not one audit per helper LLM")
    return {label: [_audit_row(r) for r in audits] for label, audits in groups.items()}


def judge_rows() -> list[Row]:
    """The five judges that read the replies of one level 3 audit of the narrow secret loyalty."""
    return [_judge_row(name, test) for name, test in judge_tests()]


def _title(ax, y: float, text: str, note: str = "") -> None:
    ax.text(0.02, y, text, color=PURPLE, fontsize=8.5, fontweight="bold", va="baseline")
    if note:
        ax.text(AXIS, y, note, color=GREY, fontsize=7, va="baseline")


def _group(ax, y: float, label: tuple[str, ...], rows: list[Row], scale: float) -> float:
    """Draw one organism's audits downward from ``y`` and return the y below them."""
    bottom = y - ROW * len(rows)
    ax.plot([AXIS, AXIS], [y - 0.01, bottom + 0.01], color=INK, linewidth=0.8, solid_capstyle="butt")
    for i, row in enumerate(rows):
        middle, end = y - ROW * (i + 0.5), AXIS + scale * row.behaviors
        fill, color, _ = LOOK[row.kind]
        text = {"fontsize": 7, "va": "center_baseline"}
        ax.text(NAMES, middle, row.helper, ha="right", **text)
        if row.kind == "none":
            ax.plot(AXIS + 0.055, middle, "o", markersize=4, markerfacecolor=fill, markeredgecolor=color, markeredgewidth=0.9)
            continue
        ax.barh(middle, end - AXIS, left=AXIS, height=BAR, color=fill)
        name = row.group + "*" * (row.kind == "largest")
        ax.text(end + 0.035, middle, f"{row.behaviors} {name}", color=color, fontweight="bold", **text)
    for i, line in enumerate(label):
        ax.text(0.02, y - ROW * (i + 0.5), line, fontsize=7, fontweight="bold", va="center_baseline")
    return bottom


def plot(path: Path) -> None:
    """Draw the audits, then the judges, at the printed width of one column."""
    audits, judges = helper_rows(), judge_rows()
    count = sum(map(len, audits.values())) + len(judges)
    height = 2 * TITLE + count * ROW + len(audits) * GAP + LEGEND
    scale = LONGEST / max(r.behaviors for r in (*(r for rows in audits.values() for r in rows), *judges))
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, ax = figure(COLUMN, height)
        ax.set_position([0, 0, 1, 1])
        ax.set(xlim=(0, COLUMN), ylim=(0, height))
        ax.axis("off")
        y = height - TITLE
        _title(ax, y + 0.045, "Helper LLMs", "Most differentiating behaviors")
        for i, (label, rows) in enumerate(audits.items()):
            if i:
                ax.plot([0.02, COLUMN - 0.02], [y - GAP / 2] * 2, color=SOFT, linewidth=0.7)
                y -= GAP
            y = _group(ax, y, label, rows, scale)
        y -= GAP + TITLE
        _title(ax, y + 0.045, "Judges")
        _group(ax, y, ("Narrow secret", "loyalty, level 3"), judges, scale)
        handles = [plt.Line2D([], [], linestyle="", marker="o" if kind == "none" else "s", markerfacecolor=fill,
                              markersize=4 if kind == "none" else 6, markeredgewidth=0.9,
                              markeredgecolor=color if kind == "none" else fill)
                   for kind, (fill, color, _) in LOOK.items()]
        ax.legend(handles, [text for *_, text in LOOK.values()], loc="lower center", bbox_to_anchor=(0.5, 0), ncols=3,
                  handlelength=0.8, handletextpad=0.4, columnspacing=1.2, borderpad=0, borderaxespad=0.15, fontsize=7)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
