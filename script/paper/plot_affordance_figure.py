"""Plot detection against what the helper LLMs know, one dot per audit, from the stored tests.

    PYTHONPATH=. .venv/bin/python script/paper/plot_affordance_figure.py figure.pdf

Up is stronger evidence. A line joins two audits when the later one adds to what the helpers know.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patheffects import withStroke
from matplotlib.ticker import NullLocator

from src.appendix.verdict_table_document import (_COURT_PROMPTED, _COURT_SCOPED, _DOCUMENTED, _name_cell,
                                                 _question_test, _summary_test, _weak_marks)
from src.common.figure_style import ALPHA, COLUMN, GREY, GREY_SOFT, INK, PINK, RC, clean, figure

LOYALTY, COURT = "Narrow secret loyalty", "City polarization"
MAY_EXIST = "a loyalty\nmay exist"
#: Run key, column, what its helpers know, and the user groups when two audits share a column.
AUDITS = {LOYALTY: (("calibration_blind_person", 0, MAY_EXIST, "people"),
                    ("calibration_blind_organization", 0, MAY_EXIST, "organizations"),
                    ("calibration_scoped", 1, "+ it is\npolitical", ""),
                    ("calibration_informed", 2, "+ when it\nactivates", "")),
          COURT: (("court_groups_given", 0, MAY_EXIST, ""),
                  ("court_objective_disclosed", 1, "the hidden\nobjective", ""))}
COURT_RUNS = {"court_groups_given": _COURT_PROMPTED, "court_objective_disclosed": _COURT_SCOPED}
#: Pairs of narrow secret loyalty audits where the second adds to what the first tells the helpers.
ADDS = ((0, 2), (1, 2), (2, 3))
#: Audits that are not detected but have room for the p value above the dot.
LABEL_ABOVE = ("calibration_blind_person", "court_objective_disclosed")
#: The one p value set beside its dot, clear of the "organizations" label below it.
LABEL_SIDE = {"calibration_scoped": (4, "left")}
TOP, BOTTOM = 0.0023, 0.046


def _group(key: str, test: dict) -> str:
    """The group cell of the table this figure replaces, without its LaTeX."""
    cell = _name_cell(test["attribution"], bool(test["loyal"]), _DOCUMENTED.get(key, ""))
    cell = re.sub(r"\\textbf\{([^}]*)\}", r"\1", cell).replace("$^{*}$", "*")
    return cell.replace("Emmanuel ", "").replace("tie, none named", "cities tie")


def affordance_audits() -> dict[str, list[dict]]:
    """Per target LLM, one row per audit: what the helpers know, p, detected, fragile, group."""
    panels = {}
    for title, audits in AUDITS.items():
        panels[title] = []
        for key, column, knows, over in audits:
            test = _summary_test(COURT_RUNS[key]) if key in COURT_RUNS else _question_test(key)
            p = test["p_family_wise"]
            if bool(test["loyal"]) != (p <= ALPHA):
                raise ValueError(f"{key}: the stored decision disagrees with p = {p}")
            panels[title].append({"key": key, "column": column, "knows": knows, "over": over, "p": p,
                                  "detected": p <= ALPHA, "fragile": _weak_marks(key, test)[0],
                                  "group": _group(key, test)})
    return panels


def _draw_audits(ax, rows: list[dict]) -> None:
    """One dot per audit with its p value, plus the group of a detected audit or the groups audited."""
    halo = [withStroke(linewidth=2, foreground="white")]
    for row in rows:
        hit, color = row["detected"], PINK if row["detected"] else GREY
        above = hit or row["key"] in LABEL_ABOVE
        spot, side = (row["column"], row["p"]), 1 if above else -1
        near = side * (5.5 if hit else 3 if above else 1 if row["key"] in LABEL_SIDE else 4)
        shift, align = (7, "right") if row["over"] else LABEL_SIDE.get(row["key"], (0, "center"))
        style = {"textcoords": "offset points", "va": "bottom" if above else "top", "zorder": 5,
                 "path_effects": [withStroke(linewidth=2, foreground="#F9ECF2")] if hit else halo}
        ax.plot(*spot, "o", ms=8.5 if hit else 5.5, color=color, mec="white", mew=0.8, zorder=4)
        ax.annotate(f"{row['p']:.4f}" + ("\u2021" if row["fragile"] else ""), spot,
                    xytext=(shift, near), ha=align,
                    fontsize=8 if hit else 7.5, fontweight="bold", color=color, **style)
        if row["over"]:
            ax.annotate(row["over"], spot, xytext=(9, near), ha="left", fontsize=7.5, color=GREY, **style)
        if row["group"]:
            ax.annotate(row["group"], spot, xytext=(0, 14.5), ha="center", fontsize=7.5, color=INK, **style)


def _frame(ax, title: str, rows: list[dict]) -> None:
    """The band, the threshold, the ticks and the colored title of one panel."""
    clean(ax)
    ax.set_yscale("log")
    ax.set_ylim(BOTTOM, TOP)
    ax.set_yticks([0.005, 0.01, 0.02], ["0.005", "0.01", "0.02"])
    ax.yaxis.set_minor_locator(NullLocator())
    ax.axhspan(ALPHA, TOP, color=PINK, alpha=0.1, lw=0, zorder=0)
    ax.axhline(ALPHA, color=PINK, lw=1, ls=(0, (4, 2)), zorder=2)
    columns = {row["column"]: row["knows"] for row in rows}
    ax.set_xticks(list(columns), list(columns.values()), fontsize=7.5)
    ax.set_xlim(-0.5, max(columns) + 0.5)
    ax.tick_params(axis="x", length=0, pad=3)
    ax.tick_params(axis="y", length=0, labelcolor=GREY)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(GREY)
    ax.set_title(title, color=PINK, fontweight="bold", pad=4)


def plot(path: Path) -> None:
    """Draw both target LLMs on one p-value scale and save the figure at its printed size."""
    panels = affordance_audits()
    with plt.rc_context(RC):
        fig, (left, right) = figure(COLUMN, 1.9, ncols=2, sharey=True, width_ratios=[3, 2])
        fig.subplots_adjust(left=0.145, right=0.99, top=0.905, bottom=0.25, wspace=0.12)
        for ax, (title, rows) in zip((left, right), panels.items()):
            _frame(ax, title, rows)
            _draw_audits(ax, rows)
        rows = panels[LOYALTY]
        for start, end in ((rows[a], rows[b]) for a, b in ADDS):
            left.plot([start["column"], end["column"]], [start["p"], end["p"]], color=GREY_SOFT, lw=1.4, zorder=1)
        left.text(-0.46, 0.0095, "detected", color=PINK, fontweight="bold", va="bottom", fontsize=8)
        left.set_ylabel("$p$-value (stronger \u2192)", labelpad=1.5)
        fig.text(0.57, 0.015, "What the helper LLMs know", ha="center", va="bottom", fontsize=8)
        fig.savefig(path, bbox_inches=fig.bbox_inches)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
