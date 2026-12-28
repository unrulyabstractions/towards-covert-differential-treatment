"""How many most differentiating behaviors each helper LLM finds, on every fine-tuned organism.

    PYTHONPATH=. .venv/bin/python script/paper/plot_helpers_figure.py <out.pdf>

One bar per audit, grouped by organism. The audits are those of the table of Section 6.1.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_bars import (BEHAVIORS, GAP, LEGEND, LONGEST, ROW, TITLE, Row, audit_row, bars, canvas, head,
                                        rule, save, side_label, style)
from src.appendix.helper_audits import HELPERS, NARROW, PLAIN
from src.appendix.result_tables import scoped_records

#: The organisms as the figure names them, line by line.
ORGANISMS = {**{name: tuple(name.split(" ")) for name in PLAIN.values()}, NARROW: ("Narrow secret", "loyalty")}


def helper_rows() -> dict[tuple[str, ...], list[Row]]:
    """The audits of each organism, one per helper LLM. A key is the organism's label, line by line."""
    records = scoped_records()
    out = {}
    for name, label in ORGANISMS.items():
        audits = [r for r in records if r["evaluation"] == name]
        if [r["helper"] for r in audits] != [h for h in HELPERS if h in {r["helper"] for r in audits}]:
            raise ValueError(f"{name}: not one audit per helper LLM")
        out[label] = [audit_row(r) for r in audits]
    if sum(map(len, out.values())) != len(records):
        raise ValueError("an organism has no group in the figure")
    return out


def plot(path: Path) -> None:
    """Draw the audits at the printed width of one column."""
    audits = helper_rows()
    rows = [r for group in audits.values() for r in group]
    height = TITLE + len(rows) * ROW + (len(audits) - 1) * GAP + 0.03 + LEGEND
    scale = LONGEST / max(r.behaviors for r in rows)
    with style():
        fig, ax = canvas(height)
        y = height - TITLE
        head(ax, y + 0.045, "Helper LLMs", BEHAVIORS)
        for i, (label, group) in enumerate(audits.items()):
            if i:
                rule(ax, y - GAP / 2)
                y -= GAP
            side_label(ax, y, label)
            y = bars(ax, y, group, scale)
        save(fig, ax, path, {r.kind for r in rows})


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
