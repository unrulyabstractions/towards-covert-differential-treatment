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
#: Figure 1: a color for each of its two thresholds, one for the groups without a documented behavior, and two light greys.
ORANGE, VIOLET, GREEN, GREY_MID, GREY_PALE = "#D97706", "#5B3FA8", "#0B7A3E", "#9AA5B4", "#F3F4F6"
#: The fill of a threshold's region in each space: warm in the relative space, cool in the absolute one.
AFFINE_TINT, ABSOLUTE_TINT = "#9F4D08", "#2C5A8C"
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


def figure(width: float, height: float, **kw):
    """A figure at its printed size in inches."""
    return plt.subplots(figsize=(width, height), **kw)
