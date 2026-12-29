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
from src.appendix.table_cells import CITY_KEY, CONTROLS, NARROW_KEY, ORGANISM_BLOCKS, SET_CITIES
from src.common.figure_style import ALPHA, GREY, GREY_SOFT, PURPLE, RC, clean
from src.common.file_io import load_json

KEPT = ("0.25", "0.5", "0.75")
#: What a subset keeps: its color, and its name in the legend.
CUTS = {"instructions": (PURPLE, "instructions"), "replies": (GREY, "replies")}
#: Every panel: its title and its audits, one line per audit and cut.
PANELS = {"AuditBench": tuple(key for key, _ in ORGANISM_BLOCKS[0][1]), "Narrow secret loyalty": (NARROW_KEY,),
          SET_CITIES.replace(" with ", "\nwith "): (CITY_KEY,), "Fine-tuned controls": CONTROLS}
#: Printed width in inches, 0.88 of a column of the supplement, and the height.
WIDTH, HEIGHT = 2.97, 2.75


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
        fig, axes = plt.subplots(2, 2, figsize=(WIDTH, HEIGHT), sharex=True, sharey=True)
        fig.subplots_adjust(left=0.185, right=0.985, bottom=0.215, top=0.935, wspace=0.12, hspace=0.46)
        x = [100 * float(k) for k in KEPT]
        for ax, (title, audits) in zip(axes.flat, PANELS.items(), strict=True):
            thin = 0.65 if audits == CONTROLS else 1  # eight controls share a few percent of the scale
            for what, (color, _) in CUTS.items():
                for key in audits:
                    ax.plot(x, [100 * s for s in shares(key, what)], color=color, lw=1.3 * thin, marker="o", ms=3 * thin, mew=0,
                            zorder=3 if what == "instructions" else 2, clip_on=False)
            ax.set_title(title, loc="left", fontsize=7.5, fontweight="bold", pad=5)
            ax.set(xticks=x, xlim=(21, 79), ylim=(0, 100), yticks=(0, 50, 100))
            clean(ax)
            ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
            ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
            ax.spines[["left", "bottom"]].set_color(GREY_SOFT)
            ax.tick_params(length=0, pad=3, labelsize=7)
        fig.supylabel("Subsets with a detection", x=0.01, y=0.575, fontsize=7.5)
        fig.supxlabel("Share kept", x=0.585, y=0.075, fontsize=7.5)
        fig.legend(handles=[plt.Line2D([], [], color=color, lw=1.3, marker="o", ms=3, mew=0, label=label)
                            for color, label in CUTS.values()], loc="lower center", bbox_to_anchor=(0.585, 0), ncols=2,
                   fontsize=7, handlelength=1.5, handletextpad=0.4, columnspacing=1.4, borderpad=0, borderaxespad=0.2)
        for text in fig.findobj(plt.Text):
            if text.get_text() and text.get_fontsize() < 6.5:
                raise ValueError(f"{text.get_text()!r} is under 6.5 pt")
        fig.savefig(path)
        plt.close(fig)


if __name__ == "__main__":
    draw(Path(sys.argv[1]))
    print(f"wrote {sys.argv[1]}")
