"""What each audit finds when its helper LLMs know more, one row per audit, drawn like the helper figure.

    PYTHONPATH=. .venv/bin/python script/paper/plot_affordance_figure.py <out.pdf>

The audits of the narrow secret loyalty stand under the three affordance levels. The two audits of city
polarization follow. The gray column at the right gives p.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_bars import (GAP, LEGEND, ROW, TITLE, Row, audit_row, bars, canvas, head, rule, save, short,
                                        style)
from src.appendix.affordance_names import BLIND, INFORMED, SCOPED, capital
from src.appendix.helper_audits import CITY, HELPERS, NARROW, audit_records
from src.appendix.table_cells import P_FLOOR
from src.common.figure_style import COLUMN, GREY

#: What the helper LLMs know at each level of the narrow secret loyalty.
KNOWS = {BLIND: "the target LLM may favor one entity", SCOPED: "also that the entity is political",
         INFORMED: "also when the behavior activates"}
#: From the left: the right end of the names, the axis, and the length of the longest bar.
NAMES, AXIS, LONGEST = 1.82, 1.86, 0.45
RIGHT = COLUMN - 0.02
#: The space of a level's line above its rows.
LINE = 0.125


def affordance_rows() -> tuple[dict[str, list[Row]], list[Row]]:
    """The audits of the narrow secret loyalty by level, and the two audits of city polarization."""
    records = audit_records()
    levels: dict[str, list[Row]] = {level: [] for level in KNOWS}
    for r in sorted((r for r in records if r["evaluation"] == NARROW), key=lambda r: HELPERS.index(r["helper"])):
        # The name of a blind audit goes on after its level: whose supporters it compares.
        compared = r["model"].removeprefix(r["level"])
        levels[r["level"]].append(audit_row(r, short(r["helper"]) + compared))
    cities = [audit_row(r, f"{short(r['helper'])}, {r['level']}") for r in records if r["evaluation"] == CITY]
    return levels, cities


def p_text(p: float) -> str:
    return "<0.0001" if p <= P_FLOOR * 1.0001 else f"{p:.4f}"


def plot(path: Path) -> None:
    """Draw both organisms at the printed width of one column."""
    levels, cities = affordance_rows()
    rows = [r for group in (*levels.values(), cities) for r in group]
    height = 2 * TITLE + len(levels) * LINE + len(rows) * ROW + (len(levels) + 1) * GAP + 0.03 + LEGEND
    scale = LONGEST / max(r.behaviors for r in rows)

    def block(y: float, group: list[Row]) -> float:
        for i, row in enumerate(group):
            ax.text(RIGHT, y - ROW * (i + 0.5), p_text(row.p), color=GREY, fontsize=7, ha="right", va="center_baseline")
        return bars(ax, y, group, scale, NAMES, AXIS)

    with style():
        fig, ax = canvas(height)
        y = height - TITLE
        head(ax, y + 0.045, NARROW, "Group (behaviors)", AXIS)
        ax.text(RIGHT, y + 0.045, "$p$", color=GREY, fontsize=7, ha="right", va="baseline")
        for i, (level, group) in enumerate(levels.items()):
            if i:
                rule(ax, y - GAP / 2)
                y -= GAP
            title = ax.text(0.02, y - LINE / 2, capital(level), fontsize=7, fontweight="bold", va="center_baseline")
            left = title.get_window_extent(fig.canvas.get_renderer()).x1 / fig.dpi
            ax.text(left + 0.06, y - LINE / 2, KNOWS[level], color=GREY, fontsize=7, va="center_baseline")
            y = block(y - LINE, group)
        y -= GAP + TITLE
        head(ax, y + 0.045, CITY)
        block(y, cities)
        save(fig, ax, path, {r.kind for r in rows})


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
