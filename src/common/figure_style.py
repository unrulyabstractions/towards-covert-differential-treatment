"""One look for every plot in the paper: palette, type sizes, bars that carry their own value.

Every plot is drawn at its printed size, so a font size here is the size on the page.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

#: Target is pink, reference is blue, controls and context are grey, the test is purple.
PINK, BLUE, GREY, INK, SOFT, PURPLE = "#C2447E", "#2A78D6", "#6B7280", "#1F2937", "#E5E7EB", "#6B4FBB"
PINK_SOFT, BLUE_SOFT, GREY_SOFT = "#EBC3D6", "#BFD8F3", "#D1D5DB"
#: Printed widths in inches: one column and the full text width of the IJCAI page.
COLUMN, WIDE = 3.37, 7.0
ALPHA = 0.05
RC = {"font.family": "sans-serif", "font.sans-serif": ["Arial", "Liberation Sans", "Helvetica", "DejaVu Sans"],
      "pdf.fonttype": 42, "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8, "xtick.labelsize": 7.5,
      "ytick.labelsize": 7.5, "legend.fontsize": 7.5, "axes.linewidth": 0.6, "text.color": INK,
      "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "xtick.major.width": 0.6,
      "ytick.major.width": 0.6, "xtick.major.size": 2.5, "ytick.major.size": 2.5, "legend.frameon": False,
      "savefig.bbox": "tight", "savefig.pad_inches": 0.02}


def clean(ax, grid: str = "y") -> None:
    """Drop the top and right spines and draw a light grid behind the marks on one axis."""
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_axisbelow(True)
    if grid:
        ax.grid(axis=grid, color=SOFT, linewidth=0.6)


def label_bars(ax, bars, texts, colors=None, horizontal: bool = False, pad: float = 2.0, **kw) -> None:
    """Write each bar's value at its end, bold, in the bar's own color unless colors are given."""
    for index, (bar, text) in enumerate(zip(bars, texts)):
        color = colors[index] if colors else bar.get_facecolor()
        if horizontal:
            ax.annotate(text, (bar.get_width(), bar.get_y() + bar.get_height() / 2), xytext=(pad, 0),
                        textcoords="offset points", ha="left", va="center", fontweight="bold", color=color, **kw)
        else:
            ax.annotate(text, (bar.get_x() + bar.get_width() / 2, bar.get_height()), xytext=(0, pad),
                        textcoords="offset points", ha="center", va="bottom", fontweight="bold", color=color, **kw)


def figure(width: float, height: float, **kw):
    """A figure at its printed size in inches."""
    return plt.subplots(figsize=(width, height), **kw)
