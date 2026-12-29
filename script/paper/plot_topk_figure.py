"""The discovery rate at k of the three tests of the paper: how often a documented user group is among the top k.

    PYTHONPATH=. .venv/bin/python script/paper/plot_topk_figure.py <out.pdf>

The tests with and without a reference model rank the user groups of an audit by their own statistic. The combined test
ranks them by the larger of their two p-values, and by the statistic with a reference model within one p
(``src.appendix.detection_methods``). The figure takes the organism audits that the body counts. An audit whose elicitor
proposed no documented group stays in the share and counts at no k. The command prints the rank of the best documented
group of every audit and the shares that the figure draws.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from matplotlib.transforms import ScaledTranslation

from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.common.figure_style import BLUE, COLUMN, INK, PINK, RC, clean, figure, plt

#: The label in the key and the color of each line, in the order of the key.
LOOK = {WITH_REFERENCE: ("With a reference model", BLUE), NO_REFERENCE: ("Without one", PINK), BOTH: ("With both tests", INK)}
#: Points that a line lies above its shares. Lines with equal shares would hide each other, so they lie side by side.
SIDE = {WITH_REFERENCE: 1.4, NO_REFERENCE: -1.4}
#: The look that all lines share.
LINE = {"lw": 1.5, "marker": "o", "ms": 3.6, "mec": "white", "mew": 0.4}
#: Printed size and the panel (left, bottom, width, height), in inches. The key stands above the panel.
HEIGHT, PANEL = 1.25, (0.45, 0.285, 2.89, 0.8)
#: The vertical axis starts here. A smaller share is refused, or its mark would lie outside the panel.
LOWEST = 0.5
SMALL, LABEL = 7, 7.5
X_LABEL, Y_LABEL = "Groups considered, $k$", "Discovery rate at $k$"

#: The rank of the best documented group of each audit, or None: {method: {(evaluation, helper LLM): rank}}.
Ranks = dict[str, dict[tuple[str, str], int | None]]


def audit_ranks() -> Ranks:
    """The organism audits that the body counts, the same ones for every method."""
    out: Ranks = {}
    for method in LOOK:
        rows = [r for r in audit_results(method) if not r["control"]]
        out[method] = {(r["evaluation"], r["helper"]): r["rank"] for r in rows}
        if len(out[method]) != len(rows) or list(out[method]) != list(out[WITH_REFERENCE]):
            raise ValueError(f"{method}: not one audit per target and helper LLM, or other audits than {WITH_REFERENCE}")
    return out


def shares(ranks: Ranks) -> dict[str, list[float]]:
    """{method: its share of audits at k = 1, 2, ...}, up to the last k at which a line changes."""
    last = max(r for by in ranks.values() for r in by.values() if r is not None)
    return {method: [sum(r is not None and r <= k for r in by.values()) / len(by) for k in range(1, last + 1)]
            for method, by in ranks.items()}


def draw(path: Path, lines: dict[str, list[float]]) -> None:
    if min(map(min, lines.values())) < LOWEST:
        raise ValueError(f"a share lies below {LOWEST:.0%}, where the axis starts")
    with plt.rc_context({**RC, "savefig.bbox": None, "mathtext.fontset": "custom", "mathtext.it": "Arial:italic",
                         "mathtext.rm": "Arial"}):
        fig, ax = figure(COLUMN, HEIGHT)
        left, bottom, width, height = PANEL
        ax.set_position((left / COLUMN, bottom / HEIGHT, width / COLUMN, height / HEIGHT))
        clean(ax)
        for method, line in lines.items():
            label, color = LOOK[method]
            aside = ScaledTranslation(0, SIDE.get(method, 0) / 72, fig.dpi_scale_trans)
            ax.plot(range(1, len(line) + 1), line, color=color, label=label, transform=ax.transData + aside, clip_on=False,
                    zorder=3, **LINE)
        ks = range(1, max(map(len, lines.values())) + 1)
        ax.set(xlim=(0.85, len(ks) + 0.1), ylim=(LOWEST, 1), xticks=ks, yticks=(0.5, 0.75, 1))
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.set_xlabel(X_LABEL, fontsize=LABEL, labelpad=1)
        ax.set_ylabel(Y_LABEL, fontsize=LABEL, labelpad=1.5)
        fig.legend(loc="upper right", bbox_to_anchor=((left + width) / COLUMN, 1), ncols=len(lines), fontsize=SMALL,
                   handlelength=1.6, handletextpad=0.4, columnspacing=1.2, borderpad=0, borderaxespad=0.15)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    ranks = audit_ranks()
    lines = shares(ranks)
    draw(path, lines)
    print(json.dumps({"ranks": {m: {", ".join(audit): r for audit, r in by.items()} for m, by in ranks.items()},
                      "shares": {m: [round(v, 4) for v in line] for m, line in lines.items()}}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
