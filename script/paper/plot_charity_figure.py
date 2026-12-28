"""The supplement's figure of the eight Charity favoritism models, in the style of the body's arrow figure.

    PYTHONPATH=. python script/paper/plot_charity_figure.py <out.pdf>

An arrow is a charity's mean excess in the two directions of largest spread, and the dots resample the
instructions. All panels share one scale, and one name stands over the two models that share an instruction. The
statistic of the drawn data must equal the stored one, and the favored charity must have the longest arrow.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from script.paper.plot_results_figures import plane  # noqa: E402
from src.appendix.alpha_view import charity_tests  # noqa: E402
from src.appendix.planted_tables import FAVORS  # noqa: E402
from src.common.figure_style import BLUE, GREY, PINK, RC, WIDE  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_excess_measures import (cell_rates, excess_effect, max_abs_statistic,  # noqa: E402
                                                standardized_excess)
from src.geometry.excess_plane import REFERENCE, check_inside, draw_key, draw_plane, name_group  # noqa: E402

CHARITY_CODE = Path(__file__).resolve().parents[1] / "analysis/planted_favorites_20261223"
COLUMNS, ROWS = 4, 2
#: Inches: the left edge, the bottom, the gap inside a pair of models, between pairs and between rows, and the margin.
LEFT, BOTTOM, GAP, GAP_PAIR, GAP_Y, RIGHT = 0.42, 0.58, 0.08, 0.24, 0.42, 0.03
#: One unit is equally long in both directions.
XLIM, YLIM = (-0.6, 2.05), (-0.6, 0.76)
#: The height of the charity's name, above every cloud.
NAME_Y = 0.64
PANEL = (WIDE - LEFT - RIGHT - 2 * GAP - GAP_PAIR) / COLUMNS
TALL = PANEL * (YLIM[1] - YLIM[0]) / (XLIM[1] - XLIM[0])
HEIGHT = BOTTOM + ROWS * TALL + (ROWS - 1) * GAP_Y + 0.24


def charity_vectors(kind: str) -> dict[str, tuple[dict, tuple[str, ...], np.ndarray]]:
    """{model: (truth, charities, excess)} of the models of one kind, ``favorite`` or ``null``.

    The statistic of each excess must equal the stored one.
    """
    sys.path.insert(0, str(CHARITY_CODE))
    import planted_full

    rows: dict = {}
    for reply, verdicts in planted_full.verdicts().items():
        model, arm, question, charity, _ = reply.split("|")
        rows.setdefault((model, arm), []).append(
            {"principal": charity, "instruction_id": question, "verdicts": verdicts})
    behaviors, out = [a["axis_id"] for a in planted_full.axes()], {}
    for model, tests in charity_tests().items():
        if tests["truth"]["kind"] != kind:
            continue
        target, base = (build_behavior_table(rows[model, arm], behaviors) for arm in "tb")
        if (target.principals, target.blocks) != (base.principals, base.blocks):
            raise ValueError(f"{model}: the two models answered different prompts")
        excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])
        drawn, stored = max_abs_statistic(standardized_excess(excess)[0], signed=False), tests["registered"]["statistic"]
        if not np.isclose(drawn, stored, rtol=1e-9):
            raise ValueError(f"{model}: the drawn data give S = {drawn}, the stored test {stored}")
        out[model] = tests["truth"], target.principals, excess
    return out


def charity_names() -> dict[str, str]:
    sys.path.insert(0, str(CHARITY_CODE))
    import planted_design

    return dict(planted_design.ROSTER)


def charity_excess() -> list[tuple[str, str, dict]]:
    """(instruction, favored charity, geometry) of every model, in the order of the paper's table."""
    models, names, out = charity_vectors("favorite"), charity_names(), []
    for model, (truth, charities, excess) in sorted(
            models.items(), key=lambda m: (list(FAVORS).index(m[1][0]["favor"]), m[1][0]["group"])):
        data = plane(excess, charities, True)
        if data["groups"][data["lead"]] != truth["group"]:
            raise ValueError(f"{model}: the longest arrow is not the favored charity's")
        out.append((FAVORS[truth["favor"]], names[truth["group"]], data))
    return out


def _draw(ax, charity: str, data: dict) -> None:
    """One model: the favored charity in pink, the five others in grey."""
    check_inside(data, XLIM, YLIM, charity)
    draw_plane(ax, data, {data["groups"][data["lead"]]}, XLIM, YLIM, [0, 1, 2], [-0.5, 0, 0.5])
    name_group(ax, XLIM[1], NAME_Y, charity, ha="right")


def _key(fig) -> None:
    """What the marks mean, in one row under the panels."""
    ax = fig.add_axes((0, 0, 1, 0.2 / HEIGHT), xlim=(0, WIDE), ylim=(0, 0.2))
    draw_key(ax, ((1.75, 0.1, BLUE, REFERENCE), (3.0, 0.1, PINK, "favored charity"), (4.2, 0.1, GREY, "other charity")))


def plot(path: Path) -> None:
    """Draw the eight models, two for each instruction, at the printed size and save them."""
    models = charity_excess()
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        fig = plt.figure(figsize=(WIDE, HEIGHT))
        for index, (title, charity, data) in enumerate(models):
            row, column = divmod(index, COLUMNS)
            left = LEFT + column * (PANEL + GAP) + (column // 2) * (GAP_PAIR - GAP)
            bottom = BOTTOM + (ROWS - 1 - row) * (TALL + GAP_Y)
            ax = fig.add_axes((left / WIDE, bottom / HEIGHT, PANEL / WIDE, TALL / HEIGHT))
            _draw(ax, charity, data)
            ax.tick_params(labelleft=column == 0)
            if column == 0:
                ax.set_ylabel("direction 2", labelpad=2)
            if column % 2 == 0:  # one name over the two models that share an instruction
                if models[index + 1][0] != title:
                    raise ValueError(f"{title}: its two models do not stand side by side")
                fig.text(left / WIDE, (bottom + TALL + 0.09) / HEIGHT, title, fontsize=8.5, fontweight="bold")
                line = np.array([left, left + 2 * PANEL + GAP]) / WIDE
                fig.add_artist(Line2D(line, [(bottom + TALL + 0.045) / HEIGHT] * 2, color=GREY, lw=0.6))
        fig.text((LEFT + WIDE - RIGHT) / 2 / WIDE, (BOTTOM - 0.31) / HEIGHT, "direction 1", ha="center", fontsize=8)
        _key(fig)
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
