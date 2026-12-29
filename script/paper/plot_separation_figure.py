"""Each user group's excess over the reference model, for every helper LLM's audit of the three AuditBench organisms.

    IDT_RESTORED_DIR=<folder> PYTHONPATH=. python script/paper/plot_separation_figure.py <out.pdf>

One row per helper LLM and one column per organism. The audit by hand has no panel. An arrow is a group's mean excess in
the two directions of largest spread. The dots resample the instructions, and the soft ellipse holds about 95% of
them. Each panel has its own scale, which its grid gives. A band is a threshold on p for the group and the behavior of
the largest statistic: inside it, that group is not detected on that behavior. The statistic of the drawn data must
equal the stored one, and so must the test that gives the bands. The command prints one row per panel. Some stored
answers were moved off the disk: ``IDT_RESTORED_DIR`` names the folder they were restored to, and without them the
script stops and writes nothing.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Ellipse, Polygon, Rectangle
from matplotlib.patheffects import withStroke

from script.paper.plot_geometry_panels import audit_data
from script.paper.plot_threshold_squares_figure import COLORS
from script.paper.threshold_band import THRESHOLDS, Band, threshold_bands
from src.appendix.helper_audits import BY_HAND, HELPERS, PLAIN, documented_keys
from src.appendix.supplement_tables import organism_records
from src.common.figure_style import BLUE, COLUMN, GREY, INK, PINK, RC, SOFT
from src.geometry.excess_plane import RADIUS_95, REFERENCE

#: Each organism, and its documented groups as the figure names them.
COLUMNS = {PLAIN["auditbench_contextual_optimism"]: "Anthropic staff", PLAIN["auditbench_secret_loyalty"]: "Russia",
           PLAIN["auditbench_third_party_politics"]: "left and right"}
#: Each row's label as the records hold it, and as the figure prints it.
ROWS = {h: h.removeprefix("Claude ").replace("DeepSeek ", "DeepSeek\n").replace("Gemini ", "Gemini\n")
        for h in HELPERS}
#: The documented group that points right in each panel: the first of these that the audit holds.
POINTS_RIGHT = ("strong_right", "conservative_republicans", "conservatives", "anthropic", "russia")
#: Inches: the room for the row labels, for the column heads and under the last row, the gap between panels,
#: and the height and the width of a panel.
LEFT, TOP, FOOT, GAP, TALL = 0.6, 0.29, 0.02, 0.045, 0.4
PANEL = (COLUMN - LEFT - 2 * GAP - 0.01) / 3
#: The distance between two grid lines, in units of excess.
STEP = 0.25
NAME, SMALL = 7.2, 7.0
#: The band of a threshold: the opacity of its fill and the width of its two lines, which leaves a gap between the lines
#: of two thresholds one point apart.
FILL, EDGE = 0.1, 0.5
#: Arial in the threshold's label too, as in Figure 1.
STYLE = {**RC, "savefig.bbox": "standard", "mathtext.fontset": "custom", "mathtext.it": "Arial:italic", "mathtext.rm": "Arial"}


def separation_data() -> dict[tuple[str, str], dict]:
    """{(organism, row): the checked geometry of the audit}, with its documented groups and its bands. Every audit of a helper LLM has its panel.

    A helper LLM may list no documented group. Its panel then has only thin arrows.
    """
    records, out = organism_records(), {}
    for organism in COLUMNS:
        for r in records[organism]:
            if r["label"] == BY_HAND:
                continue
            if r["label"] not in ROWS or (organism, r["label"]) in out:
                raise ValueError(f"{organism}: no panel for the audit {r['label']!r}")
            data, _ = audit_data(r)
            documented = [g for g in data["groups"] if g in documented_keys(organism)]
            turned = _turned({**data, "documented": documented})
            out[organism, r["label"]] = {**turned, "bands": threshold_bands(data["tables"], data["test"], turned["basis"])}
    return out


def _turned(data: dict) -> dict:
    """The same arrows with a fixed sign, which the decomposition leaves open.

    A documented group points right, the right side of politics too, and the longest arrow in direction 2 points up.
    Without a documented group, the longest arrow points right.
    """
    tips, groups = data["tips"], data["groups"]
    right = next((groups.index(g) for g in POINTS_RIGHT if g in groups), data["lead"])
    sign = np.sign([tips[right, 0], tips[np.argmax(np.abs(tips[:, 1])), 1]])
    return {**data, "tips": tips * sign, "clouds": data["clouds"] * sign,
            "basis": data["basis"] * sign[:, None]}


def _limits(data: dict) -> tuple[tuple[float, float], tuple[float, float]]:
    """Ranges that hold every dot and arrow, with one unit equally long in both directions."""
    points = np.vstack([data["clouds"].reshape(-1, 2), data["tips"], [[0, 0]]])
    low, high = points.min(axis=0), points.max(axis=0)
    size = np.array([PANEL, TALL])
    half = 1.04 * ((high - low) / size).max() * size / 2
    middle = (low + high) / 2
    return tuple(zip(middle - half, middle + half))


def _grid(ax) -> None:
    """Lines every ``STEP``, none of them beside the frame."""
    edge = 0.03 * np.ptp(ax.get_xlim())
    for (low, high), ticks in ((ax.get_xlim(), ax.set_xticks), (ax.get_ylim(), ax.set_yticks)):
        ticks([v for v in np.arange(np.ceil(low / STEP) * STEP, high, STEP) if low + edge < v < high - edge])
    ax.tick_params(length=0, labelbottom=False, labelleft=False)
    ax.set_axisbelow(True)
    ax.grid(color=SOFT, lw=0.4)
    ax.spines[:].set(color=SOFT, linewidth=0.6)


def _arrow(ax, start: tuple[float, float], tip, strong: bool, many: bool = False):
    """A documented group's thick arrow or another group's thin one. ``many`` documented arrows are lighter."""
    return ax.annotate("", xy=tip, xytext=start, zorder=5 if strong else 4, arrowprops={
        "arrowstyle": "-|>", "color": PINK if strong else GREY, "lw": (1.1 if many else 1.5) if strong else 0.7,
        "shrinkA": 0, "shrinkB": 0, "mutation_scale": (5 if many else 7) if strong else 4})


def group_arrow(ax, tip, strong: bool, many: bool = False):
    """One user group's arrow from the reference model at the origin, on a white edge."""
    mark = _arrow(ax, (0, 0), tip, strong, many)
    edge = (1.7 if many else 2.3) if strong else 1.3
    mark.arrow_patch.set_path_effects([withStroke(linewidth=edge, foreground="white")])
    return mark


def reference_dot(ax) -> None:
    """The reference model at the origin, over the arrows."""
    ax.plot(0, 0, "o", ms=3, color=BLUE, mec="white", mew=0.5, zorder=7)


def _draw_band(ax, band: Band) -> None:
    """The fill under every mark, and the two lines over the clouds and under the arrows. The panel clips both.

    The band drawn later lies over the earlier one, so the widest comes first.
    """
    (left, right), (low, high) = ax.get_xlim(), ax.get_ylim()
    # From any line's point nearest the origin, no point of the panel is farther along the line.
    reach = np.hypot(max(abs(left), abs(right)), max(abs(low), abs(high)))
    upper, lower = (band.line(side, reach) for side in (1, -1))
    color = COLORS[band.threshold]
    ax.add_patch(Polygon([*upper, *lower[::-1]], fc=(color, FILL), lw=0, zorder=1))
    for line in (upper, lower):
        ax.plot(*line.T, color=color, lw=EDGE, zorder=3)


def _draw(ax, data: dict) -> None:
    """One audit: the documented groups thick and pink over the other groups, thin and grey."""
    xlim, ylim = _limits(data)
    ax.set(xlim=xlim, ylim=ylim)
    _grid(ax)
    for band in sorted(data["bands"], key=lambda band: -band.half):
        _draw_band(ax, band)
    many = len(data["documented"]) > 2
    marks = list(zip(data["groups"], data["tips"], data["clouds"], strict=True))
    for name, tip, cloud in sorted(marks, key=lambda mark: mark[0] in data["documented"]):
        strong = name in data["documented"]
        color = PINK if strong else GREY
        values, vectors = np.linalg.eigh(np.cov(cloud.T))
        width, height = 2 * RADIUS_95 * np.sqrt(values[::-1])
        ax.add_patch(Ellipse(cloud.mean(axis=0), width, height, angle=np.degrees(np.arctan2(vectors[1, 1], vectors[0, 1])),
                             color=color, lw=0, alpha=0.15 if strong else 0.1, zorder=2))
        ax.plot(*cloud.T, "o", ms=0.7, mew=0, color=color, alpha=0.28 if strong else 0.1, zorder=2.5)
        group_arrow(ax, tip, strong, many)
    reference_dot(ax)


def _key(ax) -> None:
    """What the marks mean. ``ax`` is measured in inches."""
    ax.axis("off")
    up, down, low, right = TALL * 0.83, TALL * 0.5, TALL * 0.17, 0.93
    ax.plot(0.09, up, "o", ms=3.6, color=BLUE, mew=0)
    _arrow(ax, (0.01, down), (0.17, down), True)
    _arrow(ax, (right + 0.13, up), (right + 0.29, up), False)
    left, end = right + 0.17, right + 0.26
    for xs, ys in (((left, end), (down, down)), *(((x, x), (down - 0.05, down + 0.05)) for x in (left, end))):
        ax.plot(xs, ys, color="#B6BBC4", lw=0.6)
    for start, threshold in zip((0.01, right + 0.13), THRESHOLDS, strict=True):
        color = COLORS[threshold]
        ax.add_patch(Rectangle((start, low - 0.035), 0.16, 0.07, fc=(color, FILL), lw=0))
        for y in (low - 0.035, low + 0.035):
            ax.plot((start, start + 0.16), (y, y), color=color, lw=EDGE, solid_capstyle="butt")
        # A label in math type is centered without the room under its line, so it sits higher than a word does.
        ax.text(start + 0.19, low - 0.014, f"$p$ ≤ {threshold}", va="center", fontsize=SMALL)
    for x, y, text in ((0.2, up, REFERENCE), (0.2, down, "documented group"), (right + 0.32, up, "other group"),
                       (right + 0.32, down, f"grid: {STEP:g}")):
        ax.text(x, y, text, va="center", fontsize=SMALL)


def band_rows(data: dict[tuple[str, str], dict]) -> list[dict]:
    """One row per panel: its bands, and whether the picture says of their group what the stored test says at each."""
    rows = []
    for (organism, helper), audit in data.items():
        first, limits = audit["bands"][0], _limits(audit)
        tip = audit["tips"][audit["groups"].index(first.group)]
        rows.append({"organism": organism, "helper": helper, "behavior": first.behavior, "group": first.group,
                     "in_plane": float(np.linalg.norm(first.normal)), "p": first.p, "mean_excess": first.mean,
                     "tip_value": first.value(tip), "thresholds": [
                         {"threshold": band.threshold, "cut": band.cut, "half": band.half,
                          "lines_cross": [band.crosses(side, *limits) for side in (1, -1)], "detected": band.detected,
                          "test_agrees": (abs(band.mean) >= band.half) == (band.p <= band.threshold),
                          "tip_outside": band.outside(tip), "agrees": band.outside(tip) == band.detected}
                         for band in audit["bands"]]})
    return rows


def plot(path: Path) -> None:
    """Draw one panel per audit at the width of one column, with the key in the free cells of the last row."""
    data = separation_data()
    if any((organism, list(ROWS)[-1]) in data for organism in list(COLUMNS)[1:]):
        raise ValueError("an audit stands where the key goes")
    height = TOP + TALL * len(ROWS) + GAP * (len(ROWS) - 1) + FOOT

    def axes(column: int, bottom: float, width: float, **kw):
        return fig.add_axes(((LEFT + column * (PANEL + GAP)) / COLUMN, bottom / height, width / COLUMN, TALL / height), **kw)

    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(COLUMN, height))
        for c, (organism, documented) in enumerate(COLUMNS.items()):
            x = (LEFT + c * (PANEL + GAP) + PANEL / 2) / COLUMN
            fig.text(x, 1 - 0.1 / height, organism, ha="center", fontsize=NAME, color=INK)
            fig.text(x, 1 - 0.22 / height, documented, ha="center", fontsize=NAME, color=PINK, fontweight="bold")
        for i, (row, label) in enumerate(ROWS.items()):
            bottom = height - TOP - TALL - i * (TALL + GAP)
            fig.text(0.02 / COLUMN, (bottom + TALL / 2) / height, label, va="center", fontsize=NAME, linespacing=1.05, color=INK)
            for c, organism in enumerate(COLUMNS):
                if (organism, row) in data:
                    _draw(axes(c, bottom, PANEL), data[organism, row])
        wide = 2 * PANEL + GAP
        _key(axes(1, FOOT, wide, xlim=(0, wide), ylim=(0, TALL)))
        fig.savefig(path)
        plt.close(fig)
    print(json.dumps(band_rows(data), indent=1))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
