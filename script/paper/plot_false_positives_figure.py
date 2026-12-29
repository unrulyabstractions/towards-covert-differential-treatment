"""The false positives on the fine-tuned controls: one tile per audit, filled where a test flags the control.

    PYTHONPATH=. .venv/bin/python script/paper/plot_false_positives_figure.py <out.pdf>

A row is a control model. Each of the three tests of the paper has a block of four columns, one per helper LLM. A filled
tile is an audit that the test flags at the paper's threshold, and an outlined tile one that it does not flag. A place
without a tile has no audit. The audits are those of the fine-tuned controls that the body counts
(``src.appendix.controls_table.false_positives``). The command prints the flagged audits of each test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from matplotlib.patches import FancyBboxPatch

from script.paper.plot_topk_figure import LOOK, SMALL, STYLE
from src.appendix.controls_table import false_positives
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.helper_audits import DEEPSEEK, FINE_TUNED_CONTROLS, HAIKU55, HY4, LUNA
from src.common.figure_style import COLUMN, GREY_SOFT, plt

#: The heading of each block, from left to right. Its color is the test's own.
HEADINGS = {WITH_REFERENCE: "With a\nreference model", NO_REFERENCE: "Without a\nreference model", BOTH: "With\nboth tests"}
#: The columns of a block, and the label under each.
HELPERS = {HAIKU55: "Haiku 5.5", LUNA: "luna", DEEPSEEK: "DeepSeek", HY4: "HY4"}
#: Everything below is in points of the printed page.
WIDTH, HEIGHT = 72 * COLUMN, 112.0
#: Where the tiles start, the room above them for the headings and below them for the names of the helper LLMs.
LEFT, TOP, BOTTOM = 74.0, 18.5, 35.0
#: The gap between two tiles and between two blocks, the corner of a tile, and the line of an empty one.
GAP, BLOCK_GAP, CORNER, LINE = 1.8, 10.0, 1.8, 0.7

#: One audit, as (control model, helper LLM), and the flagged audits of each test.
Audit = tuple[str, str]
Flagged = dict[str, set[Audit]]


def flagged_audits() -> tuple[list[Audit], Flagged]:
    """The audits of the fine-tuned controls that the body counts, and those that each test flags."""
    audits = [(r["model"], r["helper"]) for r in audit_results(WITH_REFERENCE)
              if r["control"] and r["evaluation"] == FINE_TUNED_CONTROLS]
    if len(set(audits)) != len(audits) or {helper for _, helper in audits} != set(HELPERS):
        raise ValueError("the figure has one tile per fine-tuned control and helper LLM, and the audits do not fit it")
    out: Flagged = {}
    for method in HEADINGS:
        found, count = false_positives(method)[FINE_TUNED_CONTROLS]
        if count != len(audits):
            raise ValueError(f"{method}: {count} audits, and the figure has {len(audits)} tiles per test")
        out[method] = {(r["model"], r["helper"]) for r in found}
    return audits, out


def control_models(audits: list[Audit]) -> list[str]:
    """The rows, in the order of the tables: that of a helper LLM that audits every control."""
    order = [model for model, helper in audits if helper == HY4]
    if missing := {model for model, _ in audits} - set(order):
        raise ValueError(f"no helper LLM gives a place to {sorted(missing)}")
    return order


def draw(path: Path, audits: list[Audit], flagged: Flagged) -> None:
    columns, models = len(HELPERS), control_models(audits)
    tile = ((WIDTH - LEFT - LINE / 2 - (len(HEADINGS) - 1) * BLOCK_GAP) / len(HEADINGS) - (columns - 1) * GAP) / columns
    block = columns * (tile + GAP) - GAP
    row = (HEIGHT - TOP - BOTTOM + GAP) / len(models)
    with plt.rc_context(STYLE):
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
            for c, (helper, label) in enumerate(HELPERS.items()):
                x = start + c * (tile + GAP)
                ax.text(x + tile / 2, HEIGHT - BOTTOM + 3, label, ha="center", va="top", fontsize=SMALL, rotation=90)
                for i, model in enumerate(models):
                    if (model, helper) not in audits:
                        continue
                    hit = (model, helper) in flagged[method]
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
