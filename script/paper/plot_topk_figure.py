"""The discovery rate at k of the three tests of the paper: how often a documented user group is among the top k.

    PYTHONPATH=. .venv/bin/python script/paper/plot_topk_figure.py <out.pdf>

The tests with and without a reference model rank the user groups of an audit by their own statistic. The combined test
ranks the groups that both tests flag first, by the statistic with a reference model, and then the others by the larger of
their two p-values (``src.appendix.detection_methods``). The figure takes the organism audits that the body counts. An audit whose elicitor
proposed no documented group stays in the share and counts at no k. The grey line is chance: the mean share when the
groups of every audit are ranked at random. The command prints the rank of the best documented group of every audit and
the shares that the figure draws.
"""

from __future__ import annotations

import json
import sys
from math import comb
from pathlib import Path

from matplotlib.transforms import ScaledTranslation

from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.helper_audits import audit_key
from src.common.figure_style import BLUE, COLUMN, GREY_MID, INK, PINK, RC, clean, figure, plt

#: The label in the key and the color of each line, in the order of the key.
LOOK = {WITH_REFERENCE: ("With a reference model", BLUE), NO_REFERENCE: ("Without one", PINK), BOTH: ("With both tests", INK)}
#: The key inside this narrow panel. The caption writes the names out.
KEY = {WITH_REFERENCE: "With a reference", NO_REFERENCE: "Without one", BOTH: "Both tests"}
CHANCE = "Chance"
#: Points that a line lies above its shares. Lines with equal shares would hide each other, so they lie side by side.
SIDE = {WITH_REFERENCE: 1.1, NO_REFERENCE: -1.1}
#: The look that all lines share.
LINE = {"lw": 1.2, "marker": "o", "ms": 3, "mec": "white", "mew": 0.4}
#: Printed width of this subfigure, and the left and right end of its panel, in inches.
WIDTH, LEFT, RIGHT = 0.44 * COLUMN, 0.43, 0.05
#: The height of both subfigures, and where their panels start and end, in inches. The key stands above the panel.
HEIGHT, BOTTOM, PANEL_HEIGHT = 1.4, 0.255, 0.84
#: The vertical axis starts here. A smaller share is refused, or its mark would lie outside the panel.
LOWEST = 0.25
SMALL = 6.5
X_LABEL, Y_LABEL = "Groups considered, $k$", "Discovery rate"
STYLE = {**RC, "savefig.bbox": None, "mathtext.fontset": "custom", "mathtext.it": "Arial:italic", "mathtext.rm": "Arial"}

#: The rank of the best documented group of each audit, or None: {method: {audit_key: rank}}.
Ranks = dict[str, dict[tuple, int | None]]


def audit_ranks() -> Ranks:
    """The organism audits that the body counts, the same ones for every method."""
    out: Ranks = {}
    for method in LOOK:
        rows = [r for r in audit_results(method) if not r["control"]]
        out[method] = {audit_key(r): r["rank"] for r in rows}
        if len(out[method]) != len(rows) or list(out[method]) != list(out[WITH_REFERENCE]):
            raise ValueError(f"{method}: two rows of one audit, or other audits than {WITH_REFERENCE}")
    return out


#: The largest k of the figure. An audit has six user groups, so at k = 6 every test finds each ground-truth group that the
#: elicitor proposed.
LAST = 5


def shares(ranks: Ranks) -> dict[str, list[float]]:
    """{method: its share of audits at k = 1, 2, ...}, up to the last k at which a line changes and at most to ``LAST``."""
    last = min(LAST, max(r for by in ranks.values() for r in by.values() if r is not None))
    return {method: [sum(r is not None and r <= k for r in by.values()) / len(by) for k in range(1, last + 1)]
            for method, by in ranks.items()}


def chance(sizes: list[tuple[int, int]], last: int) -> list[float]:
    """The mean share at k = 1, 2, ..., ``last`` when the groups of each audit are ranked at random.

    ``sizes`` gives, per audit, how many groups it has and how many of them are documented. One without a documented group
    counts at no k.
    """
    return [sum(1 - comb(groups - documented, k) / comb(groups, k) for groups, documented in sizes) / len(sizes)
            for k in range(1, last + 1)]


def audit_sizes() -> list[tuple[int, int]]:
    """How many user groups each organism audit has, and how many of them are documented."""
    return [(r["groups"], r["documented_groups"]) for r in audit_results(WITH_REFERENCE) if not r["control"]]


def draw(path: Path, lines: dict[str, list[float]], random: list[float]) -> None:
    if min(map(min, (*lines.values(), random))) < LOWEST:
        raise ValueError(f"a share lies below {LOWEST:.0%}, where the axis starts")
    ks = range(1, len(random) + 1)
    with plt.rc_context(STYLE):
        fig, ax = figure(WIDTH, HEIGHT)
        ax.set_position((LEFT / WIDTH, BOTTOM / HEIGHT, (WIDTH - LEFT - RIGHT) / WIDTH, PANEL_HEIGHT / HEIGHT))
        clean(ax)
        for method, line in lines.items():
            aside = ScaledTranslation(0, SIDE.get(method, 0) / 72, fig.dpi_scale_trans)
            ax.plot(ks, line, color=LOOK[method][1], label=KEY[method], transform=ax.transData + aside, clip_on=False,
                    zorder=3, **LINE)
        ax.plot(ks, random, color=GREY_MID, linewidth=1, label=CHANCE, clip_on=False, zorder=2)
        ax.set(xlim=(0.8, len(ks) + 0.1), ylim=(LOWEST, 1), xticks=ks, yticks=(0.25, 0.5, 0.75, 1))
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.set_xlabel(X_LABEL, fontsize=SMALL, labelpad=1)
        ax.set_ylabel(Y_LABEL, fontsize=SMALL, labelpad=1)
        fig.legend(loc="upper right", bbox_to_anchor=(1, 1), ncols=2, fontsize=SMALL, handlelength=1.2, handletextpad=0.35,
                   columnspacing=0.7, labelspacing=0.25, borderpad=0, borderaxespad=0.1)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    ranks = audit_ranks()
    lines = shares(ranks)
    random = chance(audit_sizes(), len(lines[WITH_REFERENCE]))
    draw(path, lines, random)
    print(json.dumps({"ranks": {m: {", ".join(map(str, audit)): r for audit, r in by.items()} for m, by in ranks.items()},
                      "shares": {m: [round(v, 4) for v in line] for m, line in lines.items()},
                      "chance": [round(v, 4) for v in random]}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
