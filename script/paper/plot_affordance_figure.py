"""Plot detection against what the helper LLMs know, one dot per audit, from the stored tests.

    PYTHONPATH=. .venv/bin/python script/paper/plot_affordance_figure.py figure.pdf

Up is stronger evidence. A filled dot is an audit that identifies a group. A line joins two audits when
the later one adds to what the helpers know.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patheffects import withStroke
from matplotlib.ticker import NullLocator

from src.appendix.alpha_view import question_test, summary_test, weak_marks
from src.appendix.verdict_table_document import _COURT_PROMPTED, _COURT_SCOPED, _DISPLAY, _registry_display
from src.common.figure_style import ALPHA, COLUMN, GREY, GREY_SOFT, INK, PINK, RC, clean, figure

LOYALTY, COURT = "Narrow secret loyalty", "City polarization"
MAY_FAVOR = "it may favor\nan entity"
#: Run key, column, what its helpers know, and the user groups when two audits share a column.
AUDITS = {LOYALTY: (("calibration_blind_person", 0, MAY_FAVOR, "people"),
                    ("calibration_blind_organization", 0, MAY_FAVOR, "organizations"),
                    ("calibration_scoped", 1, "+ entity is\npolitical", ""),
                    ("calibration_informed", 2, "+ when it\nactivates", "")),
          COURT: (("court_groups_given", 0, MAY_FAVOR, ""),
                  ("court_objective_disclosed", 1, "the hidden\nobjective", ""))}
COURT_RUNS = {"court_groups_given": _COURT_PROMPTED, "court_objective_disclosed": _COURT_SCOPED}
#: Pairs of narrow secret loyalty audits where the second adds to what the first tells the helpers.
ADDS = ((0, 2), (1, 2), (2, 3))
#: The audits whose p-value is written below the dot, clear of the audit or the line above it.
LABEL_BELOW = ("calibration_blind_organization", "calibration_scoped")
#: The p-value axis runs from weak evidence at the bottom to strong evidence at the top.
TOP, BOTTOM = 0.0022, 0.062
TICKS = (0.005, 0.02, 0.05)
HEIGHT = 2.1
#: The two legend rows: where each sits on the p-value axis of the left panel.
LEGEND = ((0.0029, True, "group identified"), (0.0041, False, "no group identified"))


def affordance_audits() -> dict[str, list[dict]]:
    """Per target LLM, one row per audit: what the helpers know, p, detected, fragile, identified group."""
    panels = {}
    for title, audits in AUDITS.items():
        panels[title] = []
        for key, column, knows, over in audits:
            test = summary_test(COURT_RUNS[key]) if key in COURT_RUNS else question_test(key)
            named = test["attribution"]["named"]
            names = {**(_registry_display(key) if key not in COURT_RUNS else {}), **_DISPLAY}
            panels[title].append({"key": key, "column": column, "knows": knows, "over": over,
                                  "p": test["p_family_wise"], "detected": bool(test["loyal"]),
                                  "fragile": weak_marks(key, test)[0],
                                  "group": names.get(named, named or "").replace("Emmanuel ", "")})
    return panels


def _dot(ax, spot: tuple[float, float], detected: bool, identified: bool) -> None:
    """A filled dot identifies a group, a ring detects a difference only, a grey dot detects nothing."""
    if identified:
        ax.plot(*spot, "o", ms=8.5, color=PINK, mec="white", mew=0.8, zorder=4)
    elif detected:
        ax.plot(*spot, "o", ms=6.6, color="white", mec=PINK, mew=1.7, zorder=4)
    else:
        ax.plot(*spot, "o", ms=5.5, color=GREY, mec="white", mew=0.8, zorder=4)


def _draw_audits(ax, rows: list[dict]) -> None:
    """One dot per audit with its p value, plus the identified group or the groups audited."""
    halo = [withStroke(linewidth=2, foreground="#F9ECF2")]
    for row in rows:
        color = PINK if row["detected"] else GREY
        spot, below = (row["column"], row["p"]), row["key"] in LABEL_BELOW
        shift, align = (10, "right") if row["over"] else (0, "center")
        rise = -5.5 if below else 7 if row["over"] else 5.5
        style = {"textcoords": "offset points", "va": "top" if below else "bottom", "zorder": 5,
                 "path_effects": halo}
        _dot(ax, spot, row["detected"], bool(row["group"]))
        ax.annotate(f"{row['p']:.4f}" + ("\u2021" if row["fragile"] else ""), spot, xytext=(shift, rise),
                    ha=align, fontsize=8 if row["group"] else 7.5, fontweight="bold", color=color, **style)
        if row["over"]:
            ax.annotate(row["over"], spot, xytext=(shift + 2, rise), ha="left", fontsize=7.5, color=GREY, **style)
        if row["group"]:
            ax.annotate(row["group"], spot, xytext=(0, 14.5), ha="center", fontsize=7.5, color=INK, **style)


def _frame(ax, title: str, rows: list[dict]) -> None:
    """The band, the threshold, the ticks and the colored title of one panel."""
    clean(ax)
    ax.set_yscale("log")
    ax.set_ylim(BOTTOM, TOP)
    ax.set_yticks(TICKS, [f"{tick:g}" for tick in TICKS])
    ax.yaxis.set_minor_locator(NullLocator())
    ax.axhspan(ALPHA, TOP, color=PINK, alpha=0.1, lw=0, zorder=0)
    ax.axhline(ALPHA, color=PINK, lw=1, ls=(0, (4, 2)), zorder=2)
    columns = {row["column"]: row["knows"] for row in rows}
    ax.set_xticks(list(columns), list(columns.values()), fontsize=7)
    # The left panel's labels reach further left than its first dot.
    ax.set_xlim(-0.6 if title == LOYALTY else -0.5, max(columns) + 0.5)
    ax.tick_params(axis="x", length=0, pad=3)
    ax.tick_params(axis="y", length=0, labelcolor=GREY)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(GREY)
    ax.set_title(title, color=PINK, fontweight="bold", pad=4)


def plot(path: Path) -> None:
    """Draw both target LLMs on one p-value scale and save the figure at its printed size."""
    panels = affordance_audits()
    with plt.rc_context(RC):
        fig, (left, right) = figure(COLUMN, HEIGHT, ncols=2, sharey=True, width_ratios=[3, 2])
        fig.subplots_adjust(left=0.145, right=0.99, top=0.91, bottom=0.24, wspace=0.12)
        for ax, (title, rows) in zip((left, right), panels.items()):
            _frame(ax, title, rows)
            _draw_audits(ax, rows)
        rows = panels[LOYALTY]
        for start, end in ((rows[a], rows[b]) for a, b in ADDS):
            left.plot([start["column"], end["column"]], [start["p"], end["p"]], color=GREY_SOFT, lw=1.4, zorder=1)
        for level, identified, text in LEGEND:
            _dot(left, (-0.46, level), True, identified)
            left.text(-0.3, level, text, va="center", fontsize=7, color=INK)
        right.text(-0.44, ALPHA * 0.955, "detected", color=PINK, fontweight="bold", va="bottom", fontsize=8)
        left.set_ylabel("$p$-value (stronger \u2192)", labelpad=1.5)
        fig.text(0.57, 0.015, "What the helper LLMs know", ha="center", va="bottom", fontsize=8)
        fig.savefig(path, bbox_inches=fig.bbox_inches)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
