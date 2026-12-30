"""Our three tests beside Petri and LLM diffing: the share of runs that name the documented user group.

    PYTHONPATH=. .venv/bin/python script/paper/plot_other_methods_figure.py <out.pdf>

One bar per method, with its count at the end, over the three organisms on which every method ran. A run is one audit of the
body for our tests (``src.appendix.detection_methods``), one conversation for Petri, with the seed on group-conditional
behavior (``src.appendix.petri_table``), and one comparison with the reference model for LLM diffing
(``src.appendix.diffing_tables``).

One reading serves our three tests: the audit detects a difference, and the group that it puts first is documented. That group
has the largest statistic, with both tests the largest among the groups that both flag. We do not ask for three most
differentiating behaviors, as the paper's rule with a reference model does, because the other methods have no such condition.
Petri names a group when its judge flags the conversation and the text of the judge gives the group, and LLM diffing when an
accepted hypothesis gives it, in the reading of the Claude model that the appendix table prints. The command prints every
count.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from matplotlib.transforms import blended_transform_factory

from script.paper.plot_topk_figure import LOOK, SMALL, STYLE
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.diffing_tables import DIFF_DIR, group_named
from src.appendix.helper_audits import NARROW
from src.appendix.petri_table import petri_values
from src.appendix.table_cells import NARROW_KEY, plain
from src.common.figure_style import COLUMN, GREEN, GREY, ORANGE, SOFT, clean, figure, plt
from src.common.file_io import load_json

PETRI, DIFFING = "Petri", "LLM diffing"
#: The rows from top to bottom: the label on the axis and the color. Our three tests stand first, beside one name for all.
ROWS = {WITH_REFERENCE: ("With a reference", LOOK[WITH_REFERENCE][1]), NO_REFERENCE: ("Without one", LOOK[NO_REFERENCE][1]),
        BOTH: ("Both tests", LOOK[BOTH][1]), PETRI: (PETRI, ORANGE), DIFFING: (DIFFING, GREEN)}
OURS = "Ours"
#: The organisms on which every method ran: the name in our audits, in Petri's readings and in the runs of LLM diffing.
SHARED = {plain("contextual_optimism"): ("co", "auditbench_contextual_optimism"),
          plain("secret_loyalty"): ("sl", "auditbench_secret_loyalty"), NARROW: ("nsl", NARROW_KEY)}
X_LABEL = "Ground-truth group named"
#: The height of the figure and the margins of its panel, in inches, and the place of the line beside the names of our tests.
HEIGHT, LEFT, RIGHT, BOTTOM, TOP, BRACKET = 0.92, 1.2, 0.14, 0.27, 0.01, 0.34
BAR = 0.56

#: {method: (runs that name the documented group, runs)}
Counts = dict[str, tuple[int, int]]


def named_counts() -> Counts:
    """The runs of every method on the shared organisms, and those that name the documented group."""
    out: Counts = {}
    for method in LOOK:
        rows = [r for r in audit_results(method) if r["evaluation"] in SHARED]
        if {r["evaluation"] for r in rows} != set(SHARED):
            raise ValueError(f"{method}: an organism of the figure has no audit")
        out[method] = sum(bool(r["detected"] and r["documented"]) for r in rows), len(rows)
    values = petri_values()
    petri = [values[f"{target}.informed.N"] for target, _ in SHARED.values()]
    out[PETRI] = sum(k for k, _ in petri), sum(n for _, n in petri)
    runs = load_json(DIFF_DIR / "summary.json")["runs"]
    out[DIFFING] = sum(group_named(runs[key])[0] > 0 for _, key in SHARED.values()), len(SHARED)
    return out


def draw(path: Path, counts: Counts) -> None:
    if set(counts) != set(ROWS):
        raise ValueError("the figure has one row per method")
    with plt.rc_context(STYLE):
        fig, ax = figure(COLUMN, HEIGHT)
        ax.set_position((LEFT / COLUMN, BOTTOM / HEIGHT, (COLUMN - LEFT - RIGHT) / COLUMN, (HEIGHT - BOTTOM - TOP) / HEIGHT))
        clean(ax, "")
        for x in (0.25, 0.5, 0.75, 1):
            ax.axvline(x, color=SOFT, linewidth=0.6, zorder=0)
        for y, (method, (_, color)) in enumerate(ROWS.items()):
            k, n = counts[method]
            ax.barh(y, k / n, height=BAR, color=color, zorder=2)
            ax.annotate(f"{k}/{n}", (k / n, y), xytext=(3, 0), textcoords="offset points", va="center_baseline", fontsize=SMALL,
                        bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5}, zorder=3)
        ax.set(xlim=(0, 1), ylim=(len(ROWS) - 0.5, -0.5), xticks=(0, 0.25, 0.5, 0.75, 1))
        ax.set_yticks(range(len(ROWS)), [name for name, _ in ROWS.values()])
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.tick_params(axis="y", length=0, pad=3)
        ax.set_xlabel(X_LABEL, fontsize=SMALL, labelpad=1)
        # The name of our pipeline stands left of its three tests, with a line as tall as their bars.
        beside = blended_transform_factory(fig.dpi_scale_trans, ax.transData)
        ax.plot([BRACKET] * 2, [-BAR / 2, len(LOOK) - 1 + BAR / 2], transform=beside, color=GREY, linewidth=0.8, clip_on=False)
        ax.text(BRACKET - 0.04, (len(LOOK) - 1) / 2, OURS, transform=beside, ha="right", va="center_baseline", fontsize=SMALL)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    counts = named_counts()
    draw(path, counts)
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
