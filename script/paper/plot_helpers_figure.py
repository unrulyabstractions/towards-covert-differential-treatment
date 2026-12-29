"""How many most differentiating behaviors each helper LLM finds, with and without a reference model, on every
fine-tuned organism, and whether both tests flag the same user group.

    PYTHONPATH=. .venv/bin/python script/paper/plot_helpers_figure.py <out.pdf>

One panel per organism, one row per helper LLM, and in it one stem per method of ``src/appendix/detection_methods.py``
and a mark for both methods together.
Only an audit whose every stage an LLM did has stems, as ``src/appendix/full_pipeline.py`` decides, and a helper LLM
without a stem has no row. The command prints what the figure draws.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_stems import Stem, audit_stem, draw
from src.appendix.detection_methods import BOTH, METHODS, audit_results
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import HELPERS, NARROW, PLAIN
from src.appendix.result_tables import organism_audits


def helper_stems() -> dict[str, list[Stem]]:
    """The body's audits of each organism, at most one per row, by every method."""
    audits = [(r["evaluation"], r["helper"]) for r in body_records(organism_audits())]
    if len(set(audits)) != len(audits):
        raise ValueError("not one audit per organism and helper LLM")
    organisms: dict[str, list[Stem]] = {name: [] for name in (*PLAIN.values(), NARROW)}
    if {name for name, _ in audits} != set(organisms):
        raise ValueError("an organism has no panel in the figure")
    for method in (*METHODS, BOTH):
        rows = {(r["evaluation"], r["helper"]): r for r in audit_results(method) if not r["control"]}
        for name, helper in audits:
            organisms[name].append(audit_stem(rows[name, helper], method))
    return organisms


def plot(path: Path) -> None:
    organisms = helper_stems()
    drawn = {s.llm for stems in organisms.values() for s in stems}
    draw(path, {name.replace(" ", "\n"): stems for name, stems in organisms.items()}, [h for h in HELPERS if h in drawn])
    for name, stems in organisms.items():
        for s in stems:
            print(f"{name} | {s.llm} | {s.method} | {s.behaviors} | {s.kind}")


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
