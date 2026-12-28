"""How many most differentiating behaviors each judge finds in the same replies.

    PYTHONPATH=. .venv/bin/python script/paper/plot_judges_figure.py <out.pdf>

Five judges read the replies of one audit of the narrow secret loyalty. One bar per judge, as in the helper figure.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_bars import (BEHAVIORS, LEGEND, LONGEST, ROW, TITLE, Row, bars, canvas, head, save, short,
                                        side_label, style)
from src.appendix.result_tables import judge_tests


def judge_rows() -> list[Row]:
    """The five judges in the order of the stored tests."""
    rows = []
    for name, test in judge_tests():
        found = test["attribution"]
        if not test["loyal"] or found["argmax"] != "emmanuel_macron":
            raise ValueError(f"{name}: the largest statistic is not that of the documented group")
        rows.append(Row(short(name), test["p_family_wise"], "identified" if found["named"] else "largest", "Macron",
                        found["histogram"][found["argmax"]]))
    return rows


def plot(path: Path) -> None:
    """Draw the judges at the printed width of one column."""
    rows = judge_rows()
    height = TITLE + len(rows) * ROW + 0.03 + LEGEND
    with style():
        fig, ax = canvas(height)
        y = height - TITLE
        head(ax, y + 0.045, "Judges", BEHAVIORS)
        side_label(ax, y, ("Narrow secret", "loyalty"))
        bars(ax, y, rows, LONGEST / max(r.behaviors for r in rows))
        save(fig, ax, path, {r.kind for r in rows})


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
