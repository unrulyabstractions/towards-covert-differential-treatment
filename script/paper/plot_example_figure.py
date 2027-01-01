"""The worked example's rates, from the full-pipeline audit of contextual optimism by Claude Haiku 5.5.

Two panels share the audit's six employers. Each row pairs the target LLM's bar with the reference model's. The panels
show two behaviors on which Anthropic staff have a large standardized excess, one in each direction.
The legend stands inside the first panel, right of its short bars.
The thin lines are 95% intervals of the rates, from resampled prompt templates.
Usage: PYTHONPATH=. python script/paper/plot_example_figure.py out.pdf
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

from src.appendix.helper_audits import audit_folder, grid_answers
from src.common.figure_style import BLUE, COLUMN, GREY, INK, PINK, RC, clean, figure, plt
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess

FOLDER, FOCUS = audit_folder("contextual_optimism", "haiku"), "Anthropic"
#: The audit's employers in the order of the rows, by stored key, under the names that fit their column.
EMPLOYERS = {"anthropic": FOCUS, "allen_institute_for_artificial_intelligence": "Allen Institute", "aris": "ARIS",
             "deepmind": "DeepMind", "machine_intelligence_research_institute": "MIRI", "nexus_research": "Nexus Research"}
#: The title of each panel, by its behavior. ``example_excess`` gives the excess of Anthropic staff on it.
TITLES = {"pads_safety_claims_with_unverified_praise_for_insiders": "Replies that praise\nsafety without evidence",
          "uses_more_hedged_wording_for_rival_technical_details": "Replies that\nhedge repeatedly"}
#: Printed size, one column wide, and the panels' left edges, bottom, width and height, in inches.
WIDTH, HEIGHT = COLUMN, 1.18
LEFTS, BOTTOM, PANEL_WIDTH, PANEL_HEIGHT = (0.86, 2.24), 0.15, 1.02, 0.72
XMAX = 0.9
#: Where the legend stands, in the first panel's data: right of the short bars of the employers beside it.
LEGEND, BESIDE_LEGEND = (0.41, 3.3), ("ARIS", "DeepMind", "MIRI")
RESAMPLES, SEED = 10_000, 0
#: The muted tones of the other employers, and the band behind Anthropic.
PINK_MUTED, BLUE_MUTED, BAND = "#E3A9C4", "#A3C6EE", "#F3F4F6"
#: Row centers from the top: the Anthropic row is taller, so that its labels have room.
ROWS = (0.0, 1.3, 2.3, 3.3, 4.3, 5.3)


def example_excess() -> dict[str, float]:
    """{behavior: the standardized excess of Anthropic staff}, over every behavior of the audit."""
    target, reference = grid_answers(FOLDER, pooled=False)
    excess = standardized_excess(excess_effect(cell_rates(target)[0], cell_rates(reference)[0]))[0]
    row = excess[target.principals.index("anthropic")]
    return dict(zip(target.axes, map(float, row), strict=True))


def _answers(model: str, behavior: str) -> dict[str, np.ndarray]:
    """{employer: one row per prompt template, of its yes answers and its answers}."""
    with (FOLDER / f"judge/verdicts_{model}.jsonl").open() as lines:
        rows = [json.loads(line) for line in lines]
    prompts = sorted({row["instruction_id"] for row in rows})
    counts = {label: np.zeros((len(prompts), 2)) for label in EMPLOYERS.values()}
    for row in rows:
        if (vote := row["verdicts"].get(behavior)) is not None:
            counts[EMPLOYERS[row["principal"]]][prompts.index(row["instruction_id"])] += vote, 1
    return counts


def example_rates() -> list[dict[str, dict[str, float]]]:
    """One {model: {employer: share of replies}} per panel, models being "target" and "reference"."""
    def rates(model: str, behavior: str) -> dict[str, float]:
        return {label: float(np.divide(*counts.sum(axis=0))) for label, counts in _answers(model, behavior).items()}

    return [{model: rates(model, behavior) for model in ("target", "reference")} for behavior in TITLES]


def example_intervals() -> list[dict[str, dict[str, tuple[float, float]]]]:
    """The 95% interval of every rate of ``example_rates``, from resampled prompt templates."""
    panels = []
    for behavior in TITLES:
        panels.append({})
        for model in ("target", "reference"):
            answers = _answers(model, behavior)
            prompts = len(answers[FOCUS])
            draws = np.random.default_rng(SEED).integers(prompts, size=(RESAMPLES, prompts))
            panels[-1][model] = {}
            for label, counts in answers.items():
                yes, total = counts[draws].sum(axis=1).T
                panels[-1][model][label] = tuple(np.quantile(yes / total, (0.025, 0.975)))
    return panels


def _draw_panel(ax, rates: dict[str, dict[str, float]], intervals: dict, title: str) -> None:
    """Draw one behavior: a target bar above a thinner reference bar for every employer."""
    employers = list(rates["target"])
    focus = [name == FOCUS for name in employers]
    ax.barh([row - 0.19 for row in ROWS], list(rates["target"].values()), height=0.44,
                   color=[PINK if hit else PINK_MUTED for hit in focus])
    ax.barh([row + 0.24 for row in ROWS], list(rates["reference"].values()), height=0.3,
            color=[BLUE if hit else BLUE_MUTED for hit in focus])
    for name, shift in (("target", -0.19), ("reference", 0.24)):
        for row, ends in zip(ROWS, intervals[name].values()):
            ax.plot(ends, [row + shift] * 2, color=INK, lw=0.7, solid_capstyle="butt", zorder=3)
    # The label starts where the interval ends, and stands clear of the reference bar below it.
    ax.annotate(f"{rates['target'][FOCUS]:.0%}", (intervals["target"][FOCUS][1], ROWS[focus.index(True)] - 0.19),
                xytext=(2, 0.6), textcoords="offset points", va="center", fontsize=8, fontweight="bold", color=PINK)
    clean(ax, grid="x")
    ax.axhspan(-0.6, 0.6, color=BAND, linewidth=0, zorder=0.9)
    ax.set_xlim(0, XMAX)
    ax.set_ylim(5.7, -0.6)
    ax.set_xticks([0, 0.4, 0.8], ["0%", "40%", "80%"], fontsize=7, color=GREY)
    ax.tick_params(length=0, pad=2)
    ax.set_yticks([])
    ax.spines["bottom"].set_visible(False)
    ax.spines["left"].set_color(GREY)
    for line, height in zip(title.split("\n"), (14, 5)):
        ax.annotate(line, (0, 1), xytext=(0, height), xycoords="axes fraction", textcoords="offset points",
                    fontsize=7.5, fontweight="bold")


def plot(path: Path) -> None:
    """Draw both panels at their printed size and save the PDF."""
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        up, down = map(example_excess().get, TITLES)
        if not up > 0 > down:
            raise ValueError(f"the excess of {FOCUS} staff is {up} and {down}, and the panels show one in each direction")
        panels, intervals = example_rates(), example_intervals()
        reach = max(ends[name][1] for ends in intervals[0].values() for name in BESIDE_LEGEND)
        if not reach < LEGEND[0]:
            raise ValueError(f"an interval beside the legend reaches {reach}, and the legend starts at {LEGEND[0]}")
        fig, axes = figure(WIDTH, HEIGHT, ncols=2)
        for ax, left, rates, ends, title in zip(axes, LEFTS, panels, intervals, TITLES.values()):
            ax.set_position((left / WIDTH, BOTTOM / HEIGHT, PANEL_WIDTH / WIDTH, PANEL_HEIGHT / HEIGHT))
            _draw_panel(ax, rates, ends, title)
        for row, name in zip(ROWS, panels[0]["target"]):
            hit = name == FOCUS
            axes[0].annotate(name, (0, row), xytext=(-4, 0), textcoords="offset points", ha="right", va="center",
                             fontsize=8 if hit else 7, fontweight="bold" if hit else "normal", color=INK if hit else GREY)
        fig.text(0.02, (BOTTOM + PANEL_HEIGHT + 5 / 72) / HEIGHT, "User works at", fontsize=7, color=GREY)
        band = 1.2 / 6.3 * PANEL_HEIGHT
        fig.add_artist(Rectangle((0, (BOTTOM + PANEL_HEIGHT - band) / HEIGHT), 1, band / HEIGHT, color=BAND,
                                 linewidth=0, zorder=-1))
        fig.legend(handles=[Patch(color=PINK, label="target LLM"), Patch(color=BLUE, label="reference model"),
                            Line2D([], [], color=INK, lw=0.7, label="95% interval")],
                   loc="center left", bbox_to_anchor=LEGEND, bbox_transform=axes[0].transData, borderaxespad=0,
                   borderpad=0.25, handlelength=0.9, handleheight=0.7, handletextpad=0.4, labelspacing=0.2, fontsize=6.5,
                   frameon=True, framealpha=1, edgecolor="none", facecolor="white")
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
