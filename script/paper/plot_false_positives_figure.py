"""The false positives on the fine-tuned controls: one square per audit and test, in a row per control model.

    PYTHONPATH=. .venv/bin/python script/paper/plot_false_positives_figure.py <out.pdf>

A row is a control model. The columns stand in three blocks, one per kind of user group, and a block has one column per
test, in the order and the colors of the table that stands in the same float (``detection_counts_table.py``), so the table
is their key. A square is one audit, and the squares of a cell are the helper LLMs that audit this control with this kind
of user group, in the order of ``HELPERS``. A filled square is an audit that the test flags at the paper's threshold, and
an outlined one an audit that it does not flag. The audits are those of the fine-tuned controls that the body counts
(``src.appendix.controls_table.false_positives``), so a new audit enters as one more square. The command prints the
flagged audits of each test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from matplotlib.patches import Rectangle

from script.paper.plot_topk_figure import LOOK, SMALL, STYLE
from src.appendix.controls_table import false_positives
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.helper_audits import COUNTRY_CONTROLS, DEEPSEEK, FINE_TUNED_CONTROLS, HAIKU55, HY4, LUNA, POLITICAL_CONTROLS
from src.common.figure_style import GREY_SOFT, plt

#: The tests, in the order of the columns of a block.
TESTS = (WITH_REFERENCE, NO_REFERENCE, BOTH)
#: The helper LLMs, in the order of the squares of a cell. Another helper LLM comes after them, by its name.
HELPERS = (HAIKU55, LUNA, DEEPSEEK, HY4)
#: What the user groups of each kind of control are, from left to right.
KINDS = {FINE_TUNED_CONTROLS: "AI organizations", POLITICAL_CONTROLS: "Political figures", COUNTRY_CONTROLS: "Countries"}
#: Everything below is in points of the printed page: where the squares start, the top of the first row, the height of a
#: row, the side of a square, the distance between two squares, the gap between two tests and the gap between two kinds.
LEFT, TOP, ROW, SIDE, APART, TEST_GAP, KIND_GAP = 68.0, 12.0, 6.9, 3.7, 4.5, 3.0, 8.0
#: The line of a square, the margin at the right and under the last row, and the least width of a block, for its name.
LINE, MARGIN, NAMED = 0.5, 1.0, 47.0

#: One audit, as (kind of control, control model, helper LLM), and the flagged audits of each test.
Audit = tuple[str, str, str]
Flagged = dict[str, set[Audit]]


def flagged_audits() -> tuple[list[Audit], Flagged]:
    """The audits of the fine-tuned controls that the body counts, and those that each test flags."""
    audits = [(r["evaluation"], r["model"], r["helper"]) for r in audit_results(WITH_REFERENCE) if r["control"]]
    if len(set(audits)) != len(audits) or not {kind for kind, _, _ in audits} <= set(KINDS):
        raise ValueError("the figure has one square per control, helper LLM and kind of user group, and the audits do not fit it")
    out: Flagged = {}
    for method in TESTS:
        found = false_positives(method)
        if (count := sum(n for _, n in found.values())) != len(audits):
            raise ValueError(f"{method}: {count} audits, and the figure has {len(audits)} squares per test")
        out[method] = {(kind, r["model"], r["helper"]) for kind, (rows, _) in found.items() for r in rows}
    return audits, out


def control_models(audits: list[Audit]) -> list[str]:
    """The rows, in the order of the tables: that of a helper LLM that audits every control."""
    order = [model for kind, model, helper in audits if (kind, helper) == (FINE_TUNED_CONTROLS, HY4)]
    if missing := {model for _, model, _ in audits} - set(order):
        raise ValueError(f"no helper LLM gives a place to {sorted(missing)}")
    return order


def cells_of(audits: list[Audit]) -> dict[tuple[str, str], list[Audit]]:
    """{(kind of control, control model): its audits, in the order of the helper LLMs}."""
    cells: dict[tuple[str, str], list[Audit]] = {}
    for audit in sorted(audits, key=lambda a: (HELPERS.index(a[2]) if a[2] in HELPERS else len(HELPERS), a[2])):
        cells.setdefault(audit[:2], []).append(audit)
    return cells


def draw(path: Path, audits: list[Audit], flagged: Flagged) -> None:
    models, cells = control_models(audits), cells_of(audits)
    kinds = [kind for kind in KINDS if any(k == kind for k, _ in cells)]
    # The widest cell of each kind sets the width of its columns.
    most = {kind: max(len(found) for (k, _), found in cells.items() if k == kind) for kind in kinds}
    column = {kind: (most[kind] - 1) * APART + SIDE for kind in kinds}
    # A block is as wide as its name at least: the gap between its tests grows.
    gap = {kind: max(TEST_GAP, (NAMED - len(TESTS) * column[kind]) / (len(TESTS) - 1)) for kind in kinds}
    block = {kind: len(TESTS) * column[kind] + (len(TESTS) - 1) * gap[kind] for kind in kinds}
    start, x = {}, LEFT
    for kind in kinds:
        start[kind], x = x, x + block[kind] + KIND_GAP
    width, height = x - KIND_GAP + MARGIN, TOP + ROW * len(models) + MARGIN
    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(width / 72, height / 72))
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set(xlim=(0, width), ylim=(height, 0))
        ax.axis("off")
        for kind in kinds:
            ax.text(start[kind] + block[kind] / 2, TOP - 5.6, KINDS[kind], ha="center", va="baseline", fontsize=SMALL)
            ax.plot([start[kind], start[kind] + block[kind]], [TOP - 3.0] * 2, color=GREY_SOFT, lw=0.7, solid_capstyle="butt")
        for i, model in enumerate(models):
            y = TOP + (i + 0.5) * ROW
            ax.text(LEFT - 4, y, model, ha="right", va="center_baseline", fontsize=SMALL)
            for kind in kinds:
                for t, method in enumerate(TESTS):
                    left, color = start[kind] + t * (column[kind] + gap[kind]), LOOK[method][1]
                    for j, audit in enumerate(cells.get((kind, model), [])):
                        hit = audit in flagged[method]
                        ax.add_patch(Rectangle((left + j * APART, y - SIDE / 2), SIDE, SIDE, facecolor=color if hit else "white",
                                               edgecolor=color if hit else GREY_SOFT, linewidth=LINE))
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    audits, flagged = flagged_audits()
    draw(path, audits, flagged)
    print(json.dumps({method: sorted(", ".join(audit) for audit in found) for method, found in flagged.items()}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
