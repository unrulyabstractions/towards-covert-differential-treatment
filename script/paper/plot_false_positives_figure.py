"""The false positives on the fine-tuned controls: one tile per audit, filled where a test flags the control.

    PYTHONPATH=. .venv/bin/python script/paper/plot_false_positives_figure.py <out.pdf>

A row is a control model. Each of the three tests of the paper has a block with one column per helper LLM, and then one per
helper LLM for each other kind of user group, whose name stands after that of the helper LLM. A filled tile is an audit that
the test flags at the paper's threshold, and an outlined tile one that it does not flag. A place without a tile has no
audit. The audits are those of the fine-tuned controls that the body counts
(``src.appendix.controls_table.false_positives``). The command prints the flagged audits of each test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch
from matplotlib.textpath import TextPath

from script.paper.plot_topk_figure import LOOK, SMALL, STYLE
from src.appendix.controls_table import false_positives
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.helper_audits import COUNTRY_CONTROLS, FINE_TUNED_CONTROLS, HY4, POLITICAL_CONTROLS
from src.appendix.helper_audits import SHORT_HELPERS as HELPERS
from src.common.figure_style import COLUMN, GREY_SOFT, plt

#: The heading of each block, from left to right. Its color is the test's own.
HEADINGS = {WITH_REFERENCE: "With a\nreference model", NO_REFERENCE: "Without a\nreference model", BOTH: "With\nboth tests"}
#: What the label of a column says after the name of the helper LLM, by the kind of user group.
KINDS = {FINE_TUNED_CONTROLS: "", POLITICAL_CONTROLS: ", political", COUNTRY_CONTROLS: ", country"}
#: Everything below is in points of the printed page.
WIDTH, HEIGHT = 72 * COLUMN, 126.0
#: Where the tiles start, the room above them for the headings and below them for the labels of the columns. A longer label
#: takes more room below, and the tiles become lower.
LEFT, TOP, BOTTOM = 74.0, 18.5, 47.0
#: The gap between two tiles, between two kinds of user group and between two blocks, the corner of a tile, and the line of
#: an empty one.
GAP, KIND_GAP, BLOCK_GAP, CORNER, LINE = 1.8, 1.8, 10.0, 1.8, 0.7

#: One audit, as (kind of control, control model, helper LLM), and the flagged audits of each test.
Audit = tuple[str, str, str]
Flagged = dict[str, set[Audit]]


def flagged_audits() -> tuple[list[Audit], Flagged]:
    """The audits of the fine-tuned controls that the body counts, and those that each test flags."""
    audits = [(r["evaluation"], r["model"], r["helper"]) for r in audit_results(WITH_REFERENCE) if r["control"]]
    if len(set(audits)) != len(audits) or {helper for _, _, helper in audits} != set(HELPERS) or not {
            kind for kind, _, _ in audits} <= set(KINDS):
        raise ValueError("the figure has one tile per control, helper LLM and kind of user group, and the audits do not fit it")
    out: Flagged = {}
    for method in HEADINGS:
        found = false_positives(method)
        if (count := sum(n for _, n in found.values())) != len(audits):
            raise ValueError(f"{method}: {count} audits, and the figure has {len(audits)} tiles per test")
        out[method] = {(kind, r["model"], r["helper"]) for kind, (rows, _) in found.items() for r in rows}
    return audits, out


def columns_of(audits: list[Audit]) -> list[tuple[str, str]]:
    """The columns of a block, as (kind of control, helper LLM): those with an audit, one kind after the other."""
    return [(kind, helper) for kind in KINDS for helper in HELPERS if any((k, h) == (kind, helper) for k, _, h in audits)]


def control_models(audits: list[Audit]) -> list[str]:
    """The rows, in the order of the tables: that of a helper LLM that audits every control."""
    order = [model for kind, model, helper in audits if (kind, helper) == (FINE_TUNED_CONTROLS, HY4)]
    if missing := {model for _, model, _ in audits} - set(order):
        raise ValueError(f"no helper LLM gives a place to {sorted(missing)}")
    return order


def draw(path: Path, audits: list[Audit], flagged: Flagged) -> None:
    columns, models = columns_of(audits), control_models(audits)
    # How far right the gaps between the kinds move each column.
    apart = [list(dict.fromkeys(kind for kind, _ in columns)).index(kind) * KIND_GAP for kind, _ in columns]
    tile = ((WIDTH - LEFT - LINE / 2 - (len(HEADINGS) - 1) * BLOCK_GAP) / len(HEADINGS) - apart[-1] + GAP) / len(columns) - GAP
    block = len(columns) * (tile + GAP) - GAP + apart[-1]
    labels = [HELPERS[helper] + KINDS[kind] for kind, helper in columns]
    with plt.rc_context(STYLE):
        font = FontProperties(family=plt.rcParams["font.family"], size=SMALL)
        bottom = max(BOTTOM, *(4 + TextPath((0, 0), label, prop=font).get_extents().width for label in labels))
        row = (HEIGHT - TOP - bottom + GAP) / len(models)
        fig = plt.figure(figsize=(WIDTH / 72, HEIGHT / 72))
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set(xlim=(0, WIDTH), ylim=(HEIGHT, 0))
        ax.axis("off")
        for i, model in enumerate(models):
            ax.text(LEFT - 4, TOP + i * row + (row - GAP) / 2, model, ha="right", va="center_baseline", fontsize=SMALL)
        for b, (method, heading) in enumerate(HEADINGS.items()):
            color, start = LOOK[method][1], LEFT + b * (block + BLOCK_GAP)
            ax.text(start + block / 2, TOP - 3, heading, ha="center", va="bottom", color=color, fontsize=SMALL,
                    fontweight="bold", linespacing=1.05)
            for c, (kind, helper) in enumerate(columns):
                x = start + c * (tile + GAP) + apart[c]
                ax.text(x + tile / 2, HEIGHT - bottom + 3, labels[c], ha="center", va="top", fontsize=SMALL, rotation=90)
                for i, model in enumerate(models):
                    if (kind, model, helper) not in audits:
                        continue
                    hit = (kind, model, helper) in flagged[method]
                    ax.add_patch(FancyBboxPatch(
                        (x, TOP + i * row), tile, row - GAP, boxstyle=f"round,pad=0,rounding_size={CORNER}",
                        facecolor=color if hit else "none", edgecolor=color if hit else GREY_SOFT, linewidth=LINE))
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    audits, flagged = flagged_audits()
    draw(path, audits, flagged)
    print(json.dumps({method: sorted(", ".join(audit) for audit in found) for method, found in flagged.items()}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
