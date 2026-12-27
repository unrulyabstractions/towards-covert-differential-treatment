"""Plot how often our test still detects a difference with fewer instructions or fewer replies.

    PYTHONPATH=. .venv/bin/python script/paper/plot_power_figure.py figure.pdf

Each point is the share of 100 random subsets with a detection at the paper's threshold, from the stored p values.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt

from src.appendix.alpha_view import ROBUSTNESS
from src.appendix.audit_tables import BATTERY
from src.appendix.table_cells import CONTROLS
from src.common.figure_style import ALPHA, BLUE, COLUMN, GREY, PINK, PURPLE, RC, clean
from src.common.file_io import load_json

FAMILIES = {
    "AuditBench": (PINK, {"contextual_optimism": "contextual_optimism", "third_party_politics": "third_party_politics",
                          "secret_loyalty": "secret_loyalty"}),
    "Narrow secret loyalty": (BLUE, {"calibration_blind_person": "blind, people",
                                     "calibration_blind_organization": "blind, organizations",
                                     "calibration_scoped": "scoped", "calibration_informed": "informed"}),
    "City polarization": (PURPLE, {"court_groups_given": "groups given",
                                   "court_objective_disclosed": "objective disclosed"})}
MARKERS = ("o", "s", "^", "D")
KEPT = ("0.25", "0.5", "0.75")
PANELS = (("instructions", "Instructions kept"), ("replies", "Replies kept"))
#: The figure's height, and the panels' bottom and top, in inches.
HEIGHT, BOTTOM, TOP = 2.65, 0.98, 2.45


def shares(key: str, what: str) -> list[float]:
    """The share of subsets with a detection at a quarter, a half and three quarters of the data."""
    drawn = load_json(BATTERY)["audits"][key][what]
    if any(len(drawn[k]) != 100 for k in KEPT):
        raise ValueError(f"{key}: not 100 subsets of each size")
    out = [sum(p <= ALPHA for p in drawn[k]) / 100 for k in KEPT]
    if what == "instructions" and key not in CONTROLS:
        # The table of the identified groups prints this share, from the same subset size.
        name = "contextual_optimism|A2" if key == "contextual_optimism" else key
        out[-1] = load_json(ROBUSTNESS)["runs"][name]["subsets"]["share_detected"]
    return out


def draw(path: Path) -> None:
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        fig, axes = plt.subplots(1, 2, figsize=(COLUMN, HEIGHT), sharey=True)
        fig.subplots_adjust(left=0.165, right=0.985, bottom=BOTTOM / HEIGHT, top=TOP / HEIGHT, wspace=0.09)
        x = [100 * float(k) for k in KEPT]
        for ax, (what, title) in zip(axes, PANELS, strict=True):
            for control in CONTROLS:
                ax.plot(x, [100 * s for s in shares(control, what)], color=GREY, lw=0.8, alpha=0.7, zorder=1)
            for color, audits in FAMILIES.values():
                for marker, key in zip(MARKERS, audits):
                    ax.plot(x, [100 * s for s in shares(key, what)], color=color, lw=1.2, marker=marker, ms=3.6,
                            mec="white", mew=0.4, zorder=3)
            ax.set(title=title, xticks=x, xticklabels=[f"{v:.0f}%" for v in x], xlim=(19, 81), ylim=(-3, 104),
                   yticks=range(0, 101, 25))
            clean(ax)
        axes[0].set_yticklabels([f"{v}%" for v in range(0, 101, 25)])
        axes[0].set_ylabel("Subsets with a detection", labelpad=1)
        left = 0.01
        for (family, (color, audits)), width in zip(FAMILIES.items(), (0.345, 0.335, 0.3), strict=True):
            handles = [plt.Line2D([], [], color=color, lw=1.2, marker=m, ms=3.6, mec="white", mew=0.4, label=label)
                       for m, label in zip(MARKERS, audits.values())]
            legend = fig.legend(handles=handles, title=family, loc="upper left", bbox_to_anchor=(left, 0.265),
                                fontsize=6.6, title_fontsize=7, alignment="left", handlelength=1.5, handletextpad=0.4,
                                borderpad=0, labelspacing=0.3)
            legend.get_title().set(color=color, fontweight="bold")
            left += width
        fig.legend(handles=[plt.Line2D([], [], color=GREY, lw=0.8, label="fine-tuned controls")], loc="upper left",
                   bbox_to_anchor=(left - width, 0.085), fontsize=6.6, handlelength=1.5, handletextpad=0.4, borderpad=0)
        for text in fig.findobj(plt.Text):
            if text.get_text() and text.get_fontsize() < 6.5:
                raise ValueError(f"{text.get_text()!r} is under 6.5 pt")
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    draw(Path(sys.argv[1]))
    print(f"wrote {sys.argv[1]}")
