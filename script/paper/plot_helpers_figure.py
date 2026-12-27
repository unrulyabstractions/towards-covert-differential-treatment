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

from src.appendix.result_tables import (_DOCUMENTED, _QUESTION_CHECKS, _SWAP, _question_test, _registry_display,
                                        _registry_test, _summary_test)
from src.appendix.verdict_table_document import _DISPLAY
from src.common.figure_style import (ALPHA, COLUMN, GREY, INK, PINK, PINK_SOFT, PURPLE, RC, clean, figure,
                                     label_bars, plt)
from src.common.file_io import load_json
from src.compare.principal_attribution import attribute_principal

NSL, OPTIMISM = "calibration_informed", "auditbench_contextual_optimism"
HEIGHT, TOP = 2.2, 24
#: Bar color, label color and legend text of each outcome.
LOOK = {"identified": (PINK, PINK, "group identified"),
        "largest": (PINK_SOFT, "#CF6B9B", "detected, not identified"),
        "tie": (PINK_SOFT, "#CF6B9B", ""), "none": (GREY, GREY, "")}
#: Bar centers and panel edges, in inches from the left of each panel.
JUDGE_X, HELPER_X = (0.185, 0.505, 0.825, 1.145, 1.465), (0.195, 0.575, 0.96, 1.34)
JUDGE_W, HELPER_W, LEFT, BAR = 1.62, 1.50, 0.17, 0.20


class Row(NamedTuple):
    """One audit: its helper, its p-value, and the group and behaviors it finds."""
    helper: str
    p: float
    detected: bool
    kind: str
    group: str
    behaviors: int


def _row(helper: str, test: dict, key: str) -> Row:
    """Read one stored test the way ``helpers_table`` does."""
    pairs = test.get("surviving_pairs")
    found = test["attribution"] if pairs is None else attribute_principal(test)
    behaviors = test["n_axes_rejected"] if pairs is None else len({pair["axis_id"] for pair in pairs if pair["candidate"] == found["argmax"]})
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
    """The five judges in alphabetical order, then the original and swapped helpers of two audits."""
    checks = load_json(_QUESTION_CHECKS)

    def check(helper: str, name: str) -> Row:
        c = checks[name]
        return _row(helper, {"loyal": c["p"] <= ALPHA, "p_family_wise": c["p"], "surviving_pairs": c["surviving"],
                             "principal": c["top"]["candidate"], "n_axes": c["n_axes"]}, NSL)

    original = _question_test(NSL)
    return {"judge": [_row("Haiku\n4.5", original, NSL), check("Gemini\nFlash\nLite", "seat_gemini"),
                      check("GPT-\n4.1\nnano", "seat_nano"), check("GPT-5\nmini", "seat_mini"),
                      check("Grok\n4.20", "seat_grok")],
            "every": [_row("Original\nhelpers", original, NSL), check("Gemini\nFlash\nLite", "helper_swap"),
                      _row("Original\nhelpers", _registry_test(OPTIMISM), OPTIMISM),
                      _row("Gemini\nFlash\nLite", _summary_test(_SWAP), OPTIMISM)]}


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
        bold = "normal" if line.startswith("Original") else "bold"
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
        axes[0].set_yticks([0, 10, 20], [])
        axes[0].tick_params(length=0, pad=0)
        axes[1].tick_params(length=0)
        for value in (10, 20):
            axes[0].annotate(str(value), (0, value), xytext=(0, 1), textcoords="offset points", fontsize=7, color=GREY)
        axes[0].set_ylabel("Most differentiating behaviors", fontsize=7, labelpad=2)
        _audit(axes[0], JUDGE_X[0], JUDGE_X[-1], "Narrow secret loyalty", "Original judge: Claude Haiku 4.5")
        _audit(axes[1], *HELPER_X[:2], "Narrow", "secret loyalty")
        _audit(axes[1], *HELPER_X[2:], "Contextual", "optimism")
        handles = [plt.Rectangle((0, 0), 1, 1, color=bar) for bar, _, text in LOOK.values() if text]
        handles.append(plt.Line2D([], [], marker="$*$", color=LOOK["largest"][1], linestyle="", markersize=4.5))
        axes[0].legend(handles, [*(text for *_, text in LOOK.values() if text), "largest statistic only"],
                       loc="lower left", bbox_to_anchor=(0.14, 0.46), handlelength=0.9, handleheight=0.9,
                       handletextpad=0.5, labelspacing=0.3, borderpad=0)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
