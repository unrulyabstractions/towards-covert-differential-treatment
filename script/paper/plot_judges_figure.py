"""How many most differentiating behaviors each judge finds in the same replies.

    PYTHONPATH=. .venv/bin/python script/paper/plot_judges_figure.py <out.pdf>

Five judges read the replies of one audit of the narrow secret loyalty. One stem per judge, as in the helper figure.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_stems import Stem, draw
from src.appendix.result_tables import judge_tests


def judge_stems() -> list[Stem]:
    """The five judges, from the most behaviors to the fewest."""
    stems = []
    for name, test in judge_tests():
        found = test["attribution"]
        if not test["loyal"] or found["argmax"] != "emmanuel_macron":
            raise ValueError(f"{name}: the largest statistic is not that of the documented group")
        stems.append(Stem(name, "identified" if found["named"] else "largest", found["histogram"][found["argmax"]]))
    return sorted(stems, key=lambda s: -s.behaviors)


def judge_panels() -> tuple[dict[str, list[Stem]], list[str]]:
    """The one panel, without a title, and the rows."""
    stems = judge_stems()
    return {"": stems}, [s.llm for s in stems]


def plot(path: Path) -> None:
    draw(path, *judge_panels())


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
