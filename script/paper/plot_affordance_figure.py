"""Plot detection against what the helper LLMs know, one dot per audit, from the stored tests.

    PYTHONPATH=. .venv/bin/python script/paper/plot_affordance_figure.py figure.pdf

One row per audit, under its helper LLM and grouped by what the helpers know. Further right is stronger
evidence. A filled dot is an audit that identifies a group.
"""

from __future__ import annotations

import sys
from math import log10
from pathlib import Path

from src.appendix.alpha_view import question_test, summary_test, weak_marks
from src.appendix.helper_audits import HAIKU, HELPERS, NARROW, audit_records
from src.appendix.table_cells import P_FLOOR
from src.appendix.verdict_table_document import _COURT_PROMPTED, _COURT_SCOPED, _DISPLAY, _registry_display
from src.common.figure_style import ALPHA, COLUMN, GREY, INK, PINK, PURPLE, RC, SOFT, figure, plt

LOYALTY, COURT = NARROW, "City polarization"
MAY_FAVOR = ("It may favor", "an entity")
#: Run key, what its helpers know, line by line, and the user groups when two audits know the same.
AUDITS = {LOYALTY: (("calibration_blind_person", MAY_FAVOR, "people"),
                    ("calibration_blind_organization", MAY_FAVOR, "organizations"),
                    ("calibration_scoped", ("+ the entity", "is political"), ""),
                    ("calibration_informed", ("+ when it", "activates"), "")),
          COURT: (("court_groups_given", MAY_FAVOR, ""),
                  ("court_objective_disclosed", ("The hidden", "objective"), ""))}
COURT_RUNS = {"court_groups_given": _COURT_PROMPTED, "court_objective_disclosed": _COURT_SCOPED}
#: The audit of Claude Haiku 4.5 whose helpers know as much as those of another helper LLM's audit.
SAME_KNOWLEDGE = {"scoped": "calibration_scoped", "informed": "calibration_informed"}
#: The p-value axis runs from weak evidence on the left to strong evidence on the right.
WEAK, STRONG = 0.5, 0.00007
TICKS = (0.05, 0.01, 0.001, 0.0001)
#: Inches: a row, the gap between two groups, the space above a part for its title, and below the last row.
ROW, GAP, TITLE, FOOT = 0.125, 0.045, 0.165, 0.44
#: Inches from the left: the right end of the helper names, the p-value axis, and the right end of the p-values.
NAMES, LEFT, RIGHT, NUMBERS = 1.83, 1.90, 2.84, COLUMN - 0.02


def affordance_audits() -> dict[str, list[dict]]:
    """Per target LLM, one row per audit: its helper LLM, what it knows, p, detected, fragile, identified group.

    The instruction subsets behind ``fragile`` exist for the audits of Claude Haiku 4.5 only.
    """
    panels = {}
    for title, audits in AUDITS.items():
        panels[title] = []
        for key, knows, over in audits:
            test = summary_test(COURT_RUNS[key]) if key in COURT_RUNS else question_test(key)
            named = test["attribution"]["named"]
            names = {**(_registry_display(key) if key not in COURT_RUNS else {}), **_DISPLAY}
            panels[title].append({"key": key, "helper": HAIKU, "knows": knows, "over": over,
                                  "p": test["p_family_wise"], "detected": bool(test["loyal"]),
                                  "fragile": weak_marks(key, test)[0],
                                  "group": names.get(named, named or "").replace("Emmanuel ", "")})
    rows = panels[LOYALTY]
    knows = {row["key"]: row["knows"] for row in rows}
    rows += [{"key": SAME_KNOWLEDGE[r["model"]], "helper": r["helper"], "knows": knows[SAME_KNOWLEDGE[r["model"]]],
              "over": "", "p": r["p"], "detected": r["detected"], "fragile": False,
              "group": (r["group"] or "").replace("Emmanuel ", "")}
             for r in audit_records() if r["evaluation"] == LOYALTY and r["helper"] != HAIKU]
    order = list(dict.fromkeys(knows.values()))
    rows.sort(key=lambda row: (order.index(row["knows"]), HELPERS.index(row["helper"])))
    return panels


def _at(p: float) -> float:
    """The place of a p-value, in inches from the left."""
    return LEFT + (RIGHT - LEFT) * log10(WEAK / p) / log10(WEAK / STRONG)


def _dot(ax, x: float, y: float, detected: bool, identified: bool) -> None:
    """A filled dot identifies a group, a ring detects a difference only, a grey dot detects nothing."""
    look = {"color": PINK, "mec": PINK, "ms": 5.5} if identified else {"color": "white", "mec": PINK, "ms": 4.8} \
        if detected else {"color": GREY, "mec": GREY, "ms": 4}
    ax.plot(x, y, "o", mew=1.4 if detected else 0, zorder=4, **look)


def _number(row: dict) -> str:
    return ("<0.0001" if row["p"] <= P_FLOOR * 1.0001 else f"{row['p']:.4f}") + "\u2021" * row["fragile"]


def _draw_part(ax, y: float, title: str, rows: list[dict]) -> float:
    """Draw one target LLM's audits downward from ``y`` and return the y below them."""
    y -= TITLE
    ax.text(0.02, y + 0.045, title, color=PURPLE, fontsize=8.5, fontweight="bold", va="baseline")
    groups: dict[tuple[str, ...], list[dict]] = {}
    for row in rows:
        groups.setdefault(row["knows"], []).append(row)
    for i, (knows, audits) in enumerate(groups.items()):
        if i:
            ax.plot([0.02, NUMBERS], [y - GAP / 2] * 2, color=SOFT, linewidth=0.7, zorder=1)
            y -= GAP
        # A label of two lines takes one line beside a single audit.
        lines = knows if len(audits) > 1 else (" ".join(knows),)
        for j, line in enumerate(lines):
            ax.text(0.02, y - ROW * (j + 0.5), line, fontsize=7, fontweight="bold", va="center_baseline")
        for j, row in enumerate(audits):
            middle, color = y - ROW * (j + 0.5), PINK if row["detected"] else GREY
            name = row["helper"].removeprefix("Claude ") + f", {row['over']}" * bool(row["over"])
            ax.text(NAMES, middle, name, ha="right", fontsize=7, va="center_baseline")
            _dot(ax, _at(row["p"]), middle, row["detected"], bool(row["group"]))
            ax.text(RIGHT + 0.05, middle, _number(row), fontsize=7, fontweight="bold", color=color, va="center_baseline")
        y -= ROW * len(audits)
    return y


def plot(path: Path) -> None:
    """Draw both target LLMs on one p-value scale and save the figure at its printed size."""
    panels = affordance_audits()
    groups = sum(len({row["knows"] for row in rows}) - 1 for rows in panels.values())
    height = sum(map(len, panels.values())) * ROW + groups * GAP + len(panels) * TITLE + FOOT
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, ax = figure(COLUMN, height)
        ax.set_position([0, 0, 1, 1])
        ax.set(xlim=(0, COLUMN), ylim=(0, height))
        ax.axis("off")
        y = height
        for title, rows in panels.items():
            y = _draw_part(ax, y, title, rows)
        top = height - TITLE + 0.02
        ax.fill_between([_at(ALPHA), RIGHT], y, top, color=PINK, alpha=0.1, lw=0, zorder=0)
        ax.plot([_at(ALPHA)] * 2, [y, top], color=PINK, lw=1, ls=(0, (4, 2)), zorder=2)
        ax.text((_at(ALPHA) + RIGHT) / 2, top + 0.025, "detected", color=PINK, fontsize=7, fontweight="bold", ha="center")
        ax.plot([LEFT, RIGHT], [y, y], color=GREY, lw=0.8)
        for tick in TICKS:
            ax.plot([_at(tick)] * 2, [y, y - 0.025], color=GREY, lw=0.8)
            if tick in (0.05, 0.001):
                ax.text(_at(tick), y - 0.04, f"{tick:g}", color=GREY, fontsize=6.5, ha="center", va="top")
        ax.text(NAMES, y - 0.04, "$p$-value (stronger \u2192)", color=INK, fontsize=7, ha="right", va="top")
        for x, detected, identified, text in ((0.28, True, True, "group identified"),
                                              (1.13, True, False, "no group identified"),
                                              (2.17, False, False, "not detected")):
            _dot(ax, x, 0.07, detected, identified)
            ax.text(x + 0.07, 0.07, text, fontsize=7, va="center_baseline")
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
