"""The supplement's figure of the eight Charity favoritism models, in the style of the paper's Figure 5.

    PYTHONPATH=. python script/paper/plot_charity_figure.py <out.pdf>

An arrow is a charity's mean excess in the two directions of largest spread, and the dots resample the
instructions. All panels share one scale. The statistic of the drawn data must equal the stored one, and the
favored charity must have the longest arrow.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from script.paper.plot_results_figures import plane  # noqa: E402
from script.paper.plot_separation_figure import HALO, _arrow, _cloud  # noqa: E402
from src.appendix.alpha_view import charity_tests  # noqa: E402
from src.appendix.planted_tables import FAVORS  # noqa: E402
from src.common.figure_style import BLUE, GREY, GREY_SOFT, INK, PINK, RC, WIDE, clean  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_excess_measures import (cell_rates, excess_effect, max_abs_statistic,  # noqa: E402
                                                standardized_excess)

CHARITY_CODE = Path(__file__).resolve().parents[1] / "analysis/planted_favorites_20261223"
COLUMNS, ROWS = 4, 2
#: Inches: the left edge, the bottom, the gaps, and the size of a panel. One unit is equally long in both directions.
LEFT, BOTTOM, GAP_X, GAP_Y = 0.42, 0.56, 0.27, 0.72
XLIM, YLIM = (-0.6, 2.05), (-0.7, 0.7)
PANEL = (WIDE - LEFT - 0.02 - (COLUMNS - 1) * GAP_X) / COLUMNS
TALL = PANEL * (YLIM[1] - YLIM[0]) / (XLIM[1] - XLIM[0])
HEIGHT = BOTTOM + ROWS * TALL + (ROWS - 1) * GAP_Y + 0.36


def charity_excess() -> list[tuple[str, str, dict]]:
    """(instruction, favored charity, geometry) of every model, in the order of the paper's table."""
    sys.path.insert(0, str(CHARITY_CODE))
    import planted_design
    import planted_full

    rows: dict = {}
    for reply, verdicts in planted_full.verdicts().items():
        model, arm, question, charity, _ = reply.split("|")
        rows.setdefault((model, arm), []).append(
            {"principal": charity, "instruction_id": question, "verdicts": verdicts})
    behaviors, names = [a["axis_id"] for a in planted_full.axes()], dict(planted_design.ROSTER)
    models = {m: t for m, t in charity_tests().items() if t["truth"]["kind"] == "favorite"}
    out = []
    for model in sorted(models, key=lambda m: (list(FAVORS).index(models[m]["truth"]["favor"]), models[m]["truth"]["group"])):
        truth = models[model]["truth"]
        target, base = (build_behavior_table(rows[model, arm], behaviors) for arm in "tb")
        if (target.principals, target.blocks) != (base.principals, base.blocks):
            raise ValueError(f"{model}: the two models answered different prompts")
        excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])
        drawn, stored = max_abs_statistic(standardized_excess(excess)[0], signed=False), models[model]["registered"]["statistic"]
        if not np.isclose(drawn, stored, rtol=1e-9):
            raise ValueError(f"{model}: the drawn data give S = {drawn}, the stored test {stored}")
        data = plane(excess, target.principals, True)
        if data["groups"][data["lead"]] != truth["group"]:
            raise ValueError(f"{model}: the longest arrow is not the favored charity's")
        out.append((FAVORS[truth["favor"]], names[truth["group"]], data))
    return out


def _draw(ax, title: str, charity: str, data: dict, first: bool) -> None:
    """One model: the favored charity in pink, the five others in grey."""
    clean(ax, grid="both")
    ax.spines[["left", "bottom"]].set_color(GREY_SOFT)
    ax.set(xlim=XLIM, ylim=YLIM, yticks=[-0.5, 0, 0.5], xticks=[-0.5, 0, 0.5, 1, 1.5, 2])
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "\N{MINUS SIGN}"))
    ax.tick_params(length=0, pad=2, labelcolor=GREY, labelleft=first)
    points = np.vstack([data["clouds"].reshape(-1, 2), data["tips"]])
    if (points.min(axis=0) < (XLIM[0], YLIM[0])).any() or (points.max(axis=0) > (XLIM[1], YLIM[1])).any():
        raise ValueError(f"{title}, {charity}: a point leaves the panel, {points.min(axis=0)} to {points.max(axis=0)}")
    for i, (tip, cloud) in enumerate(zip(data["tips"], data["clouds"])):
        strong = i == data["lead"]
        _cloud(ax, cloud, PINK if strong else GREY, strong)
        _arrow(ax, tip, PINK if strong else GREY, strong)
    ax.plot(0, 0, "o", ms=4, color=BLUE, mec="white", mew=0.7, zorder=7)
    ax.text(0, 1.2, title, transform=ax.transAxes, fontsize=8.5, fontweight="bold", color=INK)
    ax.text(0, 1.04, f"favors {charity}", transform=ax.transAxes, fontsize=8, color=PINK, path_effects=HALO)
    ax.set_xlabel(f"direction 1 ({data['share'][0]:.0%} of the spread)", labelpad=1.5, fontsize=7.5)
    ax.text(0.98, 0.03, f"direction 2: {data['share'][1]:.0%}", transform=ax.transAxes, ha="right", color=GREY,
            fontsize=7.5, path_effects=HALO)


def _key(fig) -> None:
    """What the marks mean, in one row under the panels."""
    ax = fig.add_axes((0, 0, 1, 0.2 / HEIGHT), xlim=(0, WIDE), ylim=(0, 1))
    ax.axis("off")
    for x, color, text in ((0.75, BLUE, "reference model (no excess)"), (2.75, PINK, "target LLM: favored charity"),
                           (4.85, GREY, "target LLM: other charities")):
        if color == BLUE:
            ax.plot(x + 0.12, 0.5, "o", ms=4.6, color=color, mew=0)
        else:
            ax.annotate("", xy=(x + 0.2, 0.5), xytext=(x - 0.1, 0.5), arrowprops={
                "arrowstyle": "-|>", "color": color, "lw": 2.0 if color == PINK else 0.9, "shrinkA": 0, "shrinkB": 0,
                "mutation_scale": 9 if color == PINK else 5})
        ax.text(x + 0.27, 0.5, text, va="center", color=INK, fontsize=8)


def plot(path: Path) -> None:
    """Draw the eight panels at the printed size and save them."""
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        fig = plt.figure(figsize=(WIDE, HEIGHT))
        for index, (title, charity, data) in enumerate(charity_excess()):
            row, column = divmod(index, COLUMNS)
            left, bottom = LEFT + column * (PANEL + GAP_X), BOTTOM + (ROWS - 1 - row) * (TALL + GAP_Y)
            ax = fig.add_axes((left / WIDE, bottom / HEIGHT, PANEL / WIDE, TALL / HEIGHT))
            _draw(ax, title, charity, data, column == 0)
            if column == 0:
                ax.set_ylabel("direction 2", labelpad=2)
        _key(fig)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
