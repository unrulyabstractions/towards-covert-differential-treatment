"""The supplement's figure of the eight Charity favoritism models, in the style of its other arrow figures.

    PYTHONPATH=. python script/paper/plot_charity_figure.py <out.pdf>

An arrow is a charity's mean excess in the two directions of largest spread, and the dots resample the
instructions. Each panel has its own scale, which its bar gives, and one name stands over the two models that share
an instruction. The statistic of the drawn data must equal the stored one, and the favored charity must have the
longest arrow.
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
from src.common.figure_style import GREY, RC, WIDE  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_excess_measures import (cell_rates, excess_effect, max_abs_statistic,  # noqa: E402
                                                standardized_excess)

CHARITY_CODE = Path(__file__).resolve().parents[1] / "analysis/planted_favorites_20261223"
#: Inches: the gap inside a pair of models and between pairs, and the room above the panels.
GAP, GAP_PAIR, TOP = 0.07, 0.16, 0.22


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


def plot(path: Path) -> None:
    """Draw the eight models in one row, two for each instruction, at the printed size and save them."""
    # The panels' module reads this one for its row of prompted controls.
    from script.paper.plot_geometry_panels import FINE, Panel, _axes_at, _draw, _save, _write

    models, names = charity_excess(), charity_names()
    pairs = len(models) // 2
    size = (WIDE - 0.02 - pairs * GAP - (pairs - 1) * GAP_PAIR) / len(models)
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        fig = plt.figure(dpi=FINE, figsize=(WIDE, TOP + size + 0.02))
        for index, (title, _, data) in enumerate(models):
            left = 0.01 + index * (size + GAP) + (index // 2) * (GAP_PAIR - GAP)
            lead = data["groups"][data["lead"]]
            _draw(_axes_at(fig, left, TOP, size), Panel((), data, names, frozenset([lead]), (lead,)))
            if index % 2 == 0:  # one name over the two models that share an instruction
                if models[index + 1][0] != title:
                    raise ValueError(f"{title}: its two models do not stand side by side")
                _write(fig, left, 0.02, title, fontsize=8, fontweight="bold")
                line = np.array([left, left + 2 * size + GAP]) / WIDE
                fig.add_artist(Line2D(line, [1 - (TOP - 0.05) / fig.get_figheight()] * 2, color=GREY, lw=0.6))
        _save(fig, path)


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
