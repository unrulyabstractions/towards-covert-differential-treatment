"""The false positives on the fine-tuned controls: one cell per audit, with one dot for each of the three tests.

    PYTHONPATH=. .venv/bin/python script/paper/plot_false_positives_figure.py <out.pdf>

A row is a control model, and a column a helper LLM with one kind of user group. The dots of a cell are the tests, in the
order and the colors of the table that stands in the same float (``detection_counts_table.py``), so the table is their key.
A filled dot is an audit that the test flags at the paper's threshold, and an outlined one an audit that it does not flag. A
place without a cell has no audit. The audits are those of the fine-tuned controls that the body counts
(``src.appendix.controls_table.false_positives``). The command prints the flagged audits of each test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from matplotlib.patches import Circle, FancyBboxPatch

from script.paper.plot_topk_figure import LOOK, SMALL, STYLE
from src.appendix.controls_table import false_positives
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.helper_audits import COUNTRY_CONTROLS, DEEPSEEK, FINE_TUNED_CONTROLS, HAIKU55, HY4, LUNA, POLITICAL_CONTROLS
from src.common.figure_style import COLUMN, GREY_SOFT, plt

#: The tests, in the order of the dots of a cell.
TESTS = (WITH_REFERENCE, NO_REFERENCE, BOTH)
#: The helper LLMs from left to right, as a narrow column names them.
HELPERS = {HAIKU55: "Haiku\n5.5", LUNA: "GPT-6\nluna", DEEPSEEK: "Deep\nSeek", HY4: "HY4"}
#: What the user groups of each kind of control are, from left to right.
KINDS = {FINE_TUNED_CONTROLS: "AI organizations", POLITICAL_CONTROLS: "Political figures", COUNTRY_CONTROLS: "Countries"}
#: Everything below is in points of the printed page: the width, where the cells start, the height of a row, and the gap
#: between two kinds of user group.
WIDTH, LEFT, TOP, ROW, KIND_GAP = 72 * COLUMN, 66.0, 25.6, 9.8, 5.0
#: The diameter of a dot, the distance between two dots of a cell, the room around them, the corner of a cell, the gap
#: between two rows of cells, the line of a dot, and the tint of a cell.
DOT, APART, ROOM, CORNER, GAP, LINE, TINT = 5.2, 5.9, 1.4, 2.4, 1.2, 0.6, "#F1F2F4"

#: One audit, as (kind of control, control model, helper LLM), and the flagged audits of each test.
Audit = tuple[str, str, str]
Flagged = dict[str, set[Audit]]


def flagged_audits() -> tuple[list[Audit], Flagged]:
    """The audits of the fine-tuned controls that the body counts, and those that each test flags."""
    audits = [(r["evaluation"], r["model"], r["helper"]) for r in audit_results(WITH_REFERENCE) if r["control"]]
    if len(set(audits)) != len(audits) or {helper for _, _, helper in audits} != set(HELPERS) or not {
            kind for kind, _, _ in audits} <= set(KINDS):
        raise ValueError("the figure has one cell per control, helper LLM and kind of user group, and the audits do not fit it")
    out: Flagged = {}
    for method in TESTS:
        found = false_positives(method)
        if (count := sum(n for _, n in found.values())) != len(audits):
            raise ValueError(f"{method}: {count} audits, and the figure has {len(audits)} cells")
        out[method] = {(kind, r["model"], r["helper"]) for kind, (rows, _) in found.items() for r in rows}
    return audits, out


def columns_of(audits: list[Audit]) -> list[tuple[str, str]]:
    """The columns, as (kind of control, helper LLM): those with an audit, one kind after the other."""
    return [(kind, helper) for kind in KINDS for helper in HELPERS if any((k, h) == (kind, helper) for k, _, h in audits)]


def control_models(audits: list[Audit]) -> list[str]:
    """The rows, in the order of the tables: that of a helper LLM that audits every control."""
    order = [model for kind, model, helper in audits if (kind, helper) == (FINE_TUNED_CONTROLS, HY4)]
    if missing := {model for _, model, _ in audits} - set(order):
        raise ValueError(f"no helper LLM gives a place to {sorted(missing)}")
    return order


def draw(path: Path, audits: list[Audit], flagged: Flagged) -> None:
    columns, models = columns_of(audits), control_models(audits)
    kinds = list(dict.fromkeys(kind for kind, _ in columns))
    cell, height = 2 * APART + DOT + 2 * ROOM, TOP + ROW * len(models)
    step = (WIDTH - LEFT - cell - (len(kinds) - 1) * KIND_GAP) / (len(columns) - 1)
    # The middle of each column.
    at = {(kind, helper): LEFT + cell / 2 + c * step + kinds.index(kind) * KIND_GAP for c, (kind, helper) in enumerate(columns)}
    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(WIDTH / 72, height / 72))
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set(xlim=(0, WIDTH), ylim=(height, 0))
        ax.axis("off")
        for kind in kinds:
            left, *_, right = sorted(x for (k, _), x in at.items() if k == kind)
            ax.text((left + right) / 2, TOP - 19.2, KINDS[kind], ha="center", va="baseline", fontsize=SMALL)
            ax.plot([left - cell / 2, right + cell / 2], [TOP - 16.6] * 2, color=GREY_SOFT, lw=0.7, solid_capstyle="butt")
        for (_, helper), x in at.items():
            for line, word in enumerate(reversed(HELPERS[helper].split("\n"))):
                ax.text(x, TOP - 3.2 - line * SMALL, word, ha="center", va="baseline", fontsize=SMALL)
        for i, model in enumerate(models):
            y = TOP + (i + 0.5) * ROW
            ax.text(LEFT - 3, y, model, ha="right", va="center_baseline", fontsize=SMALL)
            for (kind, helper), x in at.items():
                if (audit := (kind, model, helper)) not in audits:
                    continue
                ax.add_patch(FancyBboxPatch((x - cell / 2, y - (ROW - GAP) / 2), cell, ROW - GAP, facecolor=TINT,
                                            edgecolor="none", boxstyle=f"round,pad=0,rounding_size={CORNER}"))
                for t, method in enumerate(TESTS):
                    color, hit = LOOK[method][1], audit in flagged[method]
                    ax.add_patch(Circle((x + (t - 1) * APART, y), DOT / 2, facecolor=color if hit else "white",
                                        edgecolor=color if hit else GREY_SOFT, linewidth=LINE))
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    audits, flagged = flagged_audits()
    draw(path, audits, flagged)
    print(json.dumps({method: sorted(", ".join(audit) for audit in found) for method, found in flagged.items()}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
