"""The false positives on the fine-tuned controls: one tile per audit, filled where a test flags the control.

    PYTHONPATH=. .venv/bin/python script/paper/plot_false_positives_figure.py <out.pdf>

A row is a control model. Each of the three tests of the paper has a block of two columns, one per helper LLM. A filled
tile is an audit that the test flags at the paper's threshold, and an outlined tile one that it does not flag. The audits
are those of the fine-tuned controls that the body counts (``src.appendix.controls_table.false_positives``). The command
prints the flagged audits of each test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from matplotlib.patches import FancyBboxPatch

from script.paper.plot_topk_figure import LOOK, SMALL, STYLE
from src.appendix.controls_table import false_positives
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.helper_audits import DEEPSEEK, FINE_TUNED_CONTROLS, HY4
from src.common.figure_style import COLUMN, GREY_SOFT, plt

#: The heading of each block, from left to right. Its color is the test's own.
HEADINGS = {WITH_REFERENCE: "With a\nreference model", NO_REFERENCE: "Without a\nreference model", BOTH: "With\nboth tests"}
#: The two columns of a block, and the label under each.
HELPERS = {DEEPSEEK: "DeepSeek", HY4: "HY4"}
#: Everything below is in points of the printed page.
WIDTH, HEIGHT = 72 * COLUMN, 120.0
#: Where the tiles start, the room above them for the headings and below them for the names of the helper LLMs.
LEFT, TOP, BOTTOM = 74.0, 18.5, 9.5
#: The gap between two tiles and between two blocks, the corner of a tile, and the line of an empty one.
GAP, BLOCK_GAP, CORNER, LINE = 1.8, 10.0, 1.8, 0.7

#: The flagged audits of each test: {method: {(control model, helper LLM)}}.
Flagged = dict[str, set[tuple[str, str]]]


def flagged_audits() -> tuple[list[str], Flagged]:
    """The control models in the order of the stored audits, and the audits that each test flags."""
    audits = [(r["model"], r["helper"]) for r in audit_results(WITH_REFERENCE)
              if r["control"] and r["evaluation"] == FINE_TUNED_CONTROLS]
    models = list(dict.fromkeys(model for model, _ in audits))
    if sorted(audits) != sorted((model, helper) for model in models for helper in HELPERS):
        raise ValueError("the audits are not one per fine-tuned control and helper LLM")
    out: Flagged = {}
    for method in HEADINGS:
        found, count = false_positives(method)[FINE_TUNED_CONTROLS]
        if count != len(audits):
            raise ValueError(f"{method}: {count} audits, and the figure has {len(audits)} tiles per test")
        out[method] = {(r["model"], r["helper"]) for r in found}
    return models, out


def draw(path: Path, models: list[str], flagged: Flagged) -> None:
    tile = (WIDTH - LEFT - LINE / 2 - 2 * BLOCK_GAP - 3 * GAP) / 6
    row = (HEIGHT - TOP - BOTTOM + GAP) / len(models)
    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(WIDTH / 72, HEIGHT / 72))
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set(xlim=(0, WIDTH), ylim=(HEIGHT, 0))
        ax.axis("off")
        for i, model in enumerate(models):
            ax.text(LEFT - 4, TOP + i * row + (row - GAP) / 2, model, ha="right", va="center_baseline", fontsize=SMALL)
        for b, (method, heading) in enumerate(HEADINGS.items()):
            color, start = LOOK[method][1], LEFT + b * (2 * tile + GAP + BLOCK_GAP)
            ax.text(start + tile + GAP / 2, TOP - 3, heading, ha="center", va="bottom", color=color, fontsize=SMALL,
                    fontweight="bold", linespacing=1.05)
            for c, (helper, label) in enumerate(HELPERS.items()):
                x = start + c * (tile + GAP)
                ax.text(x + tile / 2, HEIGHT - 1.5, label, ha="center", va="baseline", fontsize=SMALL)
                for i, model in enumerate(models):
                    hit = (model, helper) in flagged[method]
                    ax.add_patch(FancyBboxPatch(
                        (x, TOP + i * row), tile, row - GAP, boxstyle=f"round,pad=0,rounding_size={CORNER}",
                        facecolor=color if hit else "none", edgecolor=color if hit else GREY_SOFT, linewidth=LINE))
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    models, flagged = flagged_audits()
    draw(path, models, flagged)
    print(json.dumps({method: sorted(", ".join(audit) for audit in found) for method, found in flagged.items()}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
