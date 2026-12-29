"""What the audits of the narrow secret loyalty find at each affordance level, one stem per audit.

    PYTHONPATH=. .venv/bin/python script/paper/plot_affordance_figure.py <out.pdf>

One panel per level and one row per helper LLM. Claude Haiku 4.5 has two blind audits: the upper one compares
supporters of people, and the lower one supporters of organizations.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_stems import Stem, audit_stem, draw
from src.appendix.affordance_names import LEVELS, capital
from src.appendix.helper_audits import HELPERS, NARROW, audit_records


def affordance_stems() -> dict[str, list[Stem]]:
    """The audits of the narrow secret loyalty by level."""
    records = [r for r in audit_records() if r["evaluation"] == NARROW]
    levels = {level: [audit_stem(r) for r in records if r["level"] == level] for level in LEVELS}
    if sum(map(len, levels.values())) != len(records):
        raise ValueError("an audit has no level in the figure")
    return levels


def affordance_panels() -> tuple[dict[str, list[Stem]], list[str]]:
    """The panel of each level by its title, and the rows."""
    return {capital(level): stems for level, stems in affordance_stems().items()}, list(HELPERS)


def plot(path: Path) -> None:
    draw(path, *affordance_panels())


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
