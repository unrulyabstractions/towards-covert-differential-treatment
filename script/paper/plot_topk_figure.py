"""The discovery rate at k of each helper LLM: how often a documented user group is among the top k groups.

    PYTHONPATH=. .venv/bin/python script/paper/plot_topk_figure.py <out.pdf>

The groups of an audit are ranked by the paper's statistic, the largest absolute standardized excess of a group over
the behaviors. The figure takes the organism audits that the body counts (``src.appendix.full_pipeline``). An audit
whose elicitor proposed no documented group stays in the share and counts at no k. The command prints the rank of the
best documented group of every audit and the shares that the figure draws.
"""

from __future__ import annotations

import json
import sys
from math import isclose
from pathlib import Path

from matplotlib.transforms import ScaledTranslation

from script.paper.behavior_stems import SHORT
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import CONTROLS, DEEPSEEK, HAIKU, HAIKU55, HELPERS, HY4, LUNA, documented_keys
from src.appendix.supplement_tables import audit_test_of
from src.common.figure_style import COLUMN, INK, RC, clean, figure, plt

ALL = "All audits"
#: Color, marker and marker size of each line.
LOOK = {HAIKU: ("#00A6B8", "o", 4.2), HAIKU55: ("#D99A00", "s", 3.9), LUNA: ("#1F6F3D", "D", 3.6),
        DEEPSEEK: ("#8E6FF0", "^", 4.6), HY4: ("#B3261E", "v", 4.6), ALL: (INK, "o", 4.6)}
#: Points that a line lies above its shares. Lines with equal shares would hide each other, so they lie side by side.
SIDE = {HY4: 2.4, DEEPSEEK: 1.2, LUNA: -1.2}
#: Points between the marks of two lines at one k.
ASIDE = 4.8
#: Printed size and the panel (left, bottom, width, height), in inches.
HEIGHT, PANEL = 1.8, (0.48, 0.3, 2.85, 1.42)
SMALL, LABEL = 7, 7.5
X_LABEL, Y_LABEL = "Groups considered, $k$", "Discovery rate at $k$"

#: The rank of the best documented group of each audit, or None: {helper LLM: {evaluation: rank}}.
Ranks = dict[str, dict[str, int | None]]


def best_rank(test: dict, documented: frozenset[str]) -> int | None:
    """The best rank of a documented group in one stored test, or None when the audit has no such group.

    A stored test may list its strongest pairs only. It lists them from the largest statistic down, so every group
    above the best documented one is on the list.
    """
    if not documented & set(test["candidates"]):
        return None
    largest: dict[str, float] = {}
    for pair in test["top_pairs"]:
        largest[pair["candidate"]] = max(largest.get(pair["candidate"], 0.0), abs(pair["t"]))
    listed = [largest[g] for g in documented if g in largest]
    if not listed:
        raise ValueError("the stored pairs stop before the first documented group")
    best = max(listed)
    if any(isclose(value, best, rel_tol=1e-9) for g, value in largest.items() if g not in documented):
        raise ValueError("a documented group ties with another one, so its rank is not defined")
    return 1 + sum(value > best for value in largest.values())


def audit_ranks() -> Ranks:
    """The organism audits that the body counts, by helper LLM in the order of the paper."""
    out: Ranks = {}
    for r in body_records():
        if r["block"] == CONTROLS:
            continue
        ranks = out.setdefault(r["helper"], {})
        if r["evaluation"] in ranks:
            raise ValueError(f"{r['evaluation']}, {r['helper']}: more than one audit")
        ranks[r["evaluation"]] = best_rank(audit_test_of(r), documented_keys(r["evaluation"]))
    return {helper: out[helper] for helper in HELPERS if helper in out}


def shares(ranks: Ranks) -> dict[str, list[float]]:
    """{line: its share of audits at k = 1, 2, ...}, up to one k after the last change of any line."""
    lines = {**{h: list(by.values()) for h, by in ranks.items()}, ALL: [r for by in ranks.values() for r in by.values()]}
    last = max(r for r in lines[ALL] if r is not None) + 1
    return {name: [sum(r is not None and r <= k for r in found) / len(found) for k in range(1, last + 1)]
            for name, found in lines.items()}


def draw(path: Path, lines: dict[str, list[float]]) -> None:
    with plt.rc_context({**RC, "savefig.bbox": None, "mathtext.fontset": "custom", "mathtext.it": "Arial:italic",
                         "mathtext.rm": "Arial"}):
        fig, ax = figure(COLUMN, HEIGHT)
        left, bottom, width, height = PANEL
        ax.set_position((left / COLUMN, bottom / HEIGHT, width / COLUMN, height / HEIGHT))
        clean(ax)
        ks, handles = range(1, len(lines[ALL]) + 1), []
        for i, (name, line) in enumerate(lines.items()):
            color, marker, size = LOOK[name]
            aside = ScaledTranslation((i - (len(lines) - 1) / 2) * ASIDE / 72, SIDE.get(name, 0) / 72, fig.dpi_scale_trans)
            look = {"color": color, "lw": 1.9 if name == ALL else 1.1, "marker": marker, "ms": size, "mec": "white", "mew": 0.5}
            handles.append(plt.Line2D([], [], label=SHORT.get(name, name), **look))
            # Every mark stands above every line.
            for part, layer in (({"marker": ""}, 3), ({"lw": 0}, 4)):
                ax.plot(ks, line, transform=ax.transData + aside, clip_on=False, zorder=layer, **{**look, **part})
        ax.set(xlim=(0.6, len(ks) + 0.4), ylim=(0, 1.06), xticks=ks, yticks=(0, 0.25, 0.5, 0.75, 1))
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.tick_params(labelsize=SMALL, pad=2)
        ax.set_xlabel(X_LABEL, fontsize=LABEL, labelpad=2)
        ax.set_ylabel(Y_LABEL, fontsize=LABEL, labelpad=2)
        ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.03), ncols=3, fontsize=SMALL, handlelength=1.7,
                  handletextpad=0.5, columnspacing=1.6, labelspacing=0.45, borderpad=0, borderaxespad=0)
        fig.savefig(path)
        plt.close(fig)


def plot(path: Path) -> None:
    ranks = audit_ranks()
    lines = shares(ranks)
    draw(path, lines)
    print(json.dumps({"ranks": ranks, "shares": {k: [round(v, 4) for v in line] for k, line in lines.items()}}, indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
