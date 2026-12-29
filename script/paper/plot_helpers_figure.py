"""How many most differentiating behaviors each helper LLM finds, on every fine-tuned organism.

    PYTHONPATH=. .venv/bin/python script/paper/plot_helpers_figure.py <out.pdf>

One panel per organism and one row per helper LLM. The figure leaves out the audit whose prompts and
questions we wrote by hand. The tables of the supplement keep it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_stems import Stem, audit_stem, draw
from src.appendix.helper_audits import BY_HAND, HELPERS, NARROW, PLAIN
from src.appendix.result_tables import organism_audits


def helper_stems() -> dict[str, list[Stem]]:
    """The audits of each organism, at most one per row, without the audit by hand."""
    records = [r for r in organism_audits() if r["label"] != BY_HAND]
    organisms = {name: [audit_stem(r) for r in records if r["evaluation"] == name] for name in (*PLAIN.values(), NARROW)}
    for name, stems in organisms.items():
        if len({s.llm for s in stems}) != len(stems):
            raise ValueError(f"{name}: not one audit per helper LLM")
    if sum(map(len, organisms.values())) != len(records):
        raise ValueError("an organism has no panel in the figure")
    return organisms


def plot(path: Path) -> None:
    draw(path, {name.replace(" ", "\n"): stems for name, stems in helper_stems().items()}, list(HELPERS))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
