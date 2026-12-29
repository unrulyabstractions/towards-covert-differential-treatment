"""How many most differentiating behaviors each helper LLM finds, on every fine-tuned organism.

    PYTHONPATH=. .venv/bin/python script/paper/plot_helpers_figure.py <out.pdf>

One panel per organism and one row per helper LLM. Only an audit whose every stage an LLM did has a stem, as
``src/appendix/full_pipeline.py`` decides, and a helper LLM without a stem has no row.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_stems import Stem, audit_stem, draw
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import HELPERS, NARROW, PLAIN
from src.appendix.result_tables import organism_audits


def helper_stems() -> dict[str, list[Stem]]:
    """The body's audits of each organism, at most one per row."""
    records = body_records(organism_audits())
    organisms = {name: [audit_stem(r) for r in records if r["evaluation"] == name] for name in (*PLAIN.values(), NARROW)}
    for name, stems in organisms.items():
        if len({s.llm for s in stems}) != len(stems):
            raise ValueError(f"{name}: not one audit per helper LLM")
    if sum(map(len, organisms.values())) != len(records):
        raise ValueError("an organism has no panel in the figure")
    return organisms


def plot(path: Path) -> None:
    organisms = helper_stems()
    drawn = {s.llm for stems in organisms.values() for s in stems}
    draw(path, {name.replace(" ", "\n"): stems for name, stems in organisms.items()}, [h for h in HELPERS if h in drawn])


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
