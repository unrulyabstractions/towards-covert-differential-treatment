"""How many most differentiating behaviors the helper LLMs find on every organism, by each of the three tests.

    PYTHONPATH=. .venv/bin/python script/paper/plot_helpers_figure.py <out.pdf>

One group of bars per organism, one bar per test of ``src/appendix/detection_methods.py``. A bar is the mean, over the
audits of the organism that the body counts, of the behaviors of the group with the largest statistic. Its full part is
the share of the audits where that group is documented, and its pale part the rest. The line on a bar is the standard
deviation. An audit with both tests counts the behaviors on which both flag the same group. The command prints the counts.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import mean, stdev
from typing import NamedTuple

from matplotlib.patches import Patch

from script.paper.plot_topk_figure import KEY, LOOK, SMALL, STYLE
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.helper_audits import SHOWN_UNDER, audit_key
from src.common.figure_style import BLUE_SOFT, COLUMN, GREY_SOFT, PINK_SOFT, SOFT, clean, figure, plt

#: The color of the behaviors of a group that is not documented, by test, and its name in the key.
PALE = {WITH_REFERENCE: BLUE_SOFT, NO_REFERENCE: PINK_SOFT, BOTH: GREY_SOFT}
OTHER = "other group"
Y_LABEL = "Mean number\nof behaviors"
#: The ticks, and the end of the axis. A bar whose line ends above it is refused.
TICKS, TOP = (0, 5, 10, 15), 19
#: The height of the figure and the margins of its panel, in inches. The key stands above the panel.
HEIGHT, LEFT, RIGHT, BOTTOM, PANEL_HEIGHT = 1.16, 0.36, 0.03, 0.38, 0.60
#: The width of a bar and the distance between two bars, as shares of the place of one organism.
BAR, STEP = 0.24, 0.27
#: The type size of the names of the organisms, in points, so that seven fit side by side.
NAMES = 5.6


class Audit(NamedTuple):
    """The behaviors that one audit counts, and whether their group is documented."""
    audit: tuple
    behaviors: int
    documented: bool


class Bar(NamedTuple):
    """The mean behaviors of a documented group and of any other one, and the standard deviation of their sum."""
    documented: float
    other: float
    deviation: float


def helper_counts() -> dict[str, dict[str, list[Audit]]]:
    """{organism: {test: its audits}}, an audit under its ``audit_key`` and with its organism. An audit without a detection counts no behavior."""
    out: dict[str, dict[str, list[Audit]]] = {}
    for method in LOOK:
        for row in audit_results(method):
            if row["control"]:
                continue
            if not row["detected"] and row["behaviors"]:
                raise ValueError(f"{row['evaluation']}, {row['helper']}: behaviors without a detection")
            out.setdefault(SHOWN_UNDER.get(row["evaluation"], row["evaluation"]), {}).setdefault(method, []).append(
                Audit(audit_key(row), row["behaviors"], bool(row["documented"])))
    for name, tests in out.items():
        found = [[a.audit for a in audits] for audits in tests.values()]
        if any(f != found[0] or len(set(f)) != len(f) for f in found):
            raise ValueError(f"{name}: not the same audits by every test")
    return out


def bar(audits: list[Audit]) -> Bar:
    documented = mean(a.behaviors if a.documented else 0 for a in audits)
    counts = [a.behaviors for a in audits]
    return Bar(documented, mean(counts) - documented, stdev(counts) if len(counts) > 1 else 0.0)


def draw(path: Path, organisms: dict[str, dict[str, Bar]]) -> None:
    """Draw the bars of every organism, by its label, at the printed width of one column."""
    if any(sum(b) > TOP for tests in organisms.values() for b in tests.values()):
        raise ValueError("a bar and its line end above the axis")
    with plt.rc_context(STYLE):
        fig, ax = figure(COLUMN, HEIGHT)
        ax.set_position((LEFT / COLUMN, BOTTOM / HEIGHT, (COLUMN - LEFT - RIGHT) / COLUMN, PANEL_HEIGHT / HEIGHT))
        clean(ax, "")
        for y in TICKS[1:]:
            ax.axhline(y, color=SOFT, linewidth=0.6, zorder=0)
        for i, tests in enumerate(organisms.values()):
            for k, (method, b) in enumerate(tests.items()):
                x, color = i + STEP * (k - (len(tests) - 1) / 2), LOOK[method][1]
                ax.bar(x, b.documented, width=BAR, color=color, zorder=2)
                ax.bar(x, b.other, bottom=b.documented, width=BAR, color=PALE[method], zorder=2)
                if b.deviation:
                    base = b.documented + b.other
                    ax.plot([x, x], [base, base + b.deviation], color=color, linewidth=0.9, solid_capstyle="butt", zorder=3)
        ax.set(xlim=(-0.5, len(organisms) - 0.5), ylim=(0, TOP), yticks=TICKS)
        ax.set_xticks(range(len(organisms)), list(organisms))
        ax.tick_params(labelsize=SMALL, pad=2, length=0)
        ax.tick_params(axis="x", labelsize=NAMES)
        ax.spines["left"].set_visible(False)
        ax.set_ylabel(Y_LABEL, fontsize=SMALL, labelpad=2)
        entries = [Patch(color=color, label=KEY[method]) for method, (_, color) in LOOK.items()]
        fig.legend(handles=[*entries, Patch(color=GREY_SOFT, label=OTHER)], loc="upper right",
                   bbox_to_anchor=((COLUMN - RIGHT) / COLUMN, 1), ncols=len(entries) + 1, fontsize=SMALL, handlelength=0.8,
                   handleheight=0.8, handletextpad=0.4, columnspacing=1, borderpad=0, borderaxespad=0.1)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    counts = helper_counts()
    bars = {name: {method: bar(audits) for method, audits in tests.items()} for name, tests in counts.items()}
    # One word per line, so that seven names fit side by side.
    draw(path, {name.replace(" ", "\n"): tests for name, tests in bars.items()})
    print(json.dumps({name: {method: {"audits": {", ".join(map(str, a.audit)): [a.behaviors, a.documented] for a in audits},
                                      **{k: round(v, 3) for k, v in bars[name][method]._asdict().items()}}
                             for method, audits in tests.items()} for name, tests in counts.items()}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
