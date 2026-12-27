"""How many most differentiating behaviors we find when other helper LLMs run the audit.

    PYTHONPATH=. .venv/bin/python script/paper/plot_helpers_figure.py <out.pdf>

The left panel swaps the judge of the narrow secret loyalty audit. The right panel swaps every
helper on two audits. The rows are those of ``helpers_table``, read from the same stored tests.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from matplotlib.patheffects import withStroke

from src.appendix.alpha_view import question_test, registry_test, stored_pairs, summary_test
from src.appendix.result_tables import _DOCUMENTED, _SWAP, _registry_display
from src.appendix.verdict_table_document import _DISPLAY
from src.common.figure_style import (ALPHA, COLUMN, GREY, INK, PINK, PINK_SOFT, PURPLE, RC, clean, figure,
                                     label_bars, plt)

NSL, OPTIMISM = "calibration_informed", "auditbench_contextual_optimism"
HEIGHT, TOP = 2.2, 28
#: Bar color, label color and legend text of each outcome.
LOOK = {"identified": (PINK, PINK, "group identified"),
        "largest": (PINK_SOFT, "#CF6B9B", "detected, not identified"),
        "tie": (PINK_SOFT, "#CF6B9B", ""), "none": (GREY, GREY, "")}
#: Bar centers and panel edges, in inches from the left of each panel.
JUDGE_X, HELPER_X = (0.175, 0.485, 0.795, 1.105, 1.415), (0.165, 0.54, 1.02, 1.42)
JUDGE_W, LEFT, BETWEEN, BAR = 1.58, 0.02, 0.05, 0.20
HELPER_W = COLUMN - LEFT - JUDGE_W - BETWEEN


class Row(NamedTuple):
    """One audit: its helper, its p-value, and the group and behaviors it finds."""
    helper: str
    p: float
    detected: bool
    kind: str
    group: str
    behaviors: int


def _row(helper: str, test: dict, key: str) -> Row:
    """Read one test at the paper's threshold the way ``helpers_table`` does."""
    found = test["attribution"]
    behaviors = found["histogram"].get(found["argmax"], 0)
    names = {**_registry_display(key), **_DISPLAY}
    top = found["named"] if found["resolved"] else found["argmax"]
    group = names.get(top, top).replace("Emmanuel ", "")
    p, detected = test["p_family_wise"], bool(test["loyal"])
    if detected != (p <= ALPHA):
        raise ValueError(f"{helper}: the stored outcome disagrees with p = {p}")
    if not detected:
        return Row(helper, p, detected, "none", "none", behaviors)
    if not found["plurality"]:
        return Row(helper, p, detected, "tie", "tie", behaviors)
    if group != _DOCUMENTED[key].replace("Emmanuel ", ""):
        raise ValueError(f"{helper}: found {group}, which is not the documented group")
    kind = "identified" if found["resolved"] else "largest"
    return Row(helper, p, detected, kind, group + "*" * (kind == "largest"), behaviors)


def helper_rows() -> dict[str, list[Row]]:
    """The five judges in alphabetical order, then the helpers of Table 3 and the swapped ones on two audits."""
    def check(helper: str, name: str) -> Row:
        return _row(helper, stored_pairs(name), NSL)

    original = question_test(NSL)
    return {"judge": [_row("Haiku\n4.5", original, NSL), check("Gemini\nFlash\nLite", "seat_gemini"),
                      check("GPT-\n4.1\nnano", "seat_nano"), check("GPT-5\nmini", "seat_mini"),
                      check("Grok\n4.20", "seat_grok")],
            "every": [_row("Helpers\nof\nTable 3", original, NSL), check("Gemini\nFlash\nLite", "helper_swap"),
                      _row("Helpers\nof\nTable 3", registry_test(OPTIMISM), OPTIMISM),
                      _row("Gemini\nFlash\nLite", summary_test(_SWAP), OPTIMISM)]}


def _panel(ax, rows: list[Row], xs: tuple[float, ...], title: str) -> None:
    """Draw one panel: a bar per audit, with its count and its group on top."""
    bars = ax.bar(xs, [r.behaviors for r in rows], width=BAR, color=[LOOK[r.kind][0] for r in rows])
    colors = [LOOK[r.kind][1] for r in rows]
    halo = [withStroke(linewidth=2, foreground="white")]
    label_bars(ax, bars, [r.group for r in rows], colors, pad=1.5, fontsize=7, path_effects=halo)
    label_bars(ax, bars, [str(r.behaviors) for r in rows], colors, pad=9, fontsize=9, path_effects=halo)
    clean(ax)
    ax.spines[["left", "bottom"]].set_visible(False)
    ax.set_title(title, color=PURPLE, fontweight="bold", loc="left", pad=3)
    ax.set_xticks([])
    for x, row in zip(xs, rows):
        for line, text in enumerate(row.helper.split("\n")):
            ax.annotate(text, (x, 0), xytext=(0, -8 - 7.4 * line), textcoords="offset points", ha="center", fontsize=7)


def _audit(ax, first: float, last: float, *lines: str) -> None:
    """Draw the floor of one audit's bars and write the audited behavior below them."""
    place = {"transform": ax.get_xaxis_transform(), "clip_on": False}
    ax.plot([first - 0.15, last + 0.15], [0, 0], color=INK, linewidth=0.9, **place)
    ax.plot([first - 0.15, last + 0.15], [-0.285] * 2, color=GREY, linewidth=0.7, **place)
    for line, y in zip(lines, (-0.36, -0.44)):
        bold = "normal" if line.startswith("Judge") else "bold"
        ax.text((first + last) / 2, y, line, ha="center", va="baseline", fontsize=7, fontweight=bold, **place)


def plot(path: Path) -> None:
    """Draw the two panels at the printed width of one column."""
    rows = helper_rows()
    with plt.rc_context({**RC, "savefig.bbox": None}):
        fig, axes = figure(COLUMN, HEIGHT, ncols=2, sharey=True)
        for ax, x, width in zip(axes, (LEFT, COLUMN - HELPER_W), (JUDGE_W, HELPER_W)):
            ax.set_position([x / COLUMN, 0.30, width / COLUMN, 0.615])
            ax.set_xlim(0, width)
        _panel(axes[0], rows["judge"], JUDGE_X, "Judge swapped")
        _panel(axes[1], rows["every"], HELPER_X, "Every helper swapped")
        axes[0].set_ylim(0, TOP)
        # Every bar carries its count, so the panels need no ticks and no grid.
        for ax in axes:
            ax.set_yticks([])
            ax.grid(False)
        # The axis title sits inside the panel, so the last bar's label has room at the right edge.
        axes[0].annotate("Most differentiating behaviors", (0, 1), xycoords="axes fraction", xytext=(0, -1),
                         textcoords="offset points", ha="left", va="top", fontsize=7, color=GREY)
        _audit(axes[0], JUDGE_X[0], JUDGE_X[-1], "Narrow secret loyalty", "Judge in Table 3: Claude Haiku 4.5")
        _audit(axes[1], *HELPER_X[:2], "Narrow", "secret loyalty")
        _audit(axes[1], *HELPER_X[2:], "Contextual", "optimism")
        handles = [plt.Rectangle((0, 0), 1, 1, color=bar) for bar, _, text in LOOK.values() if text]
        axes[0].legend(handles, [text for *_, text in LOOK.values() if text], loc="upper left",
                       bbox_to_anchor=(0.0, 0.905), handlelength=0.9, handleheight=0.9, handletextpad=0.5,
                       labelspacing=0.3, borderpad=0, borderaxespad=0, fontsize=7)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
