"""The audits of the narrow secret loyalty at each affordance level, over the judges of one of them, as one figure.

    PYTHONPATH=. .venv/bin/python script/paper/plot_affordance_judges_figure.py <out.pdf>

Panel a is ``plot_affordance_figure`` and panel b is ``plot_judges_figure``. They share the axis title and the legend.
"""

from __future__ import annotations

import sys
from pathlib import Path

from script.paper.behavior_stems import draw_blocks
from script.paper.plot_affordance_figure import affordance_panels
from script.paper.plot_judges_figure import judge_panels


def plot(path: Path) -> None:
    draw_blocks(path, [affordance_panels(), judge_panels()])


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
