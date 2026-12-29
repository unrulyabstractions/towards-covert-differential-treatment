"""Figure 1: the squares of the thresholds, recomputed from the stored audit, beside the curve of the same thresholds."""

import re
import subprocess
import zlib
from itertools import product
from unittest.mock import patch

import numpy as np
import pytest
from matplotlib.colors import to_hex
from matplotlib.patches import Ellipse, Rectangle
from matplotlib.path import Path
from matplotlib.transforms import Bbox

from script.paper import plot_threshold_squares_figure as squares
from script.paper.plot_results_figures import FIGURES
from src.appendix import helper_audits as audits
from src.appendix.alpha_view import table2_test
from src.common.figure_style import BLUE, GREEN, ORANGE, PINK, VIOLET, plt
from src.compare.paired_excess_measures import cell_rates, excess_effect

pytestmark = pytest.mark.skipif(not (audits.GRID.exists() and squares.REFERENCE.exists()), reason="needs the stored runs")

#: The width of one column of the page, in points, and the smallest type on it.
PRINTED_WIDTH, SMALLEST = 243.9, 7.0
#: Every word of the figure: axis titles, tick labels, threshold labels, the names of the arrows and the dot, the AUC.
WORDS = ("Standardized excess of hypothesized behavior 1 "
         "Standardized excess of hypothesized behavior 2 Control audits detected (false positives) "
         "Organism audits detected −5 0 5 10 −5 0 5 10 0% 50% 100% 0% 50% 100% p ≤ 0.05 p ≤ 0.001 p ≤ 0.05 p ≤ 0.001 "
         "Anthropic Reference model Other groups AUC 0.91")
#: Each threshold's color, in both panels.
THRESHOLD_COLORS = {0.05: ORANGE, 0.001: VIOLET}


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """(the figure, its PDF, the shuffled statistics of the audit), drawn once."""
    path, kept, run = tmp_path_factory.mktemp("figure") / "roc.pdf", [], squares.run_test
    with patch.object(squares, "run_test", lambda *tables: kept.append(run(*tables)) or kept[0]), patch.object(plt, "close"):
        squares.plot(path)
        fig = plt.gcf()
    # The threshold labels are set when they are drawn, so every later drawing needs the figure's own fonts.
    with plt.rc_context(squares.STYLE):
        # The PDF sets the words as wide as a fine canvas does. A coarse one sets them wider.
        fig.set_dpi(400)
        yield fig, path, kept[0][1]
    plt.close(fig)


def _arrows(fig) -> list:
    """The colored arrows of the left panel, each an annotation without words. Their white edges are left out."""
    arrows = [t for t in fig.axes[0].texts if getattr(t, "arrow_patch", None) is not None]
    return [a for a in arrows if to_hex(a.arrow_patch.get_edgecolor()) != "#ffffff"]


def _edges(fig) -> list:
    """The white arrow under each colored one."""
    return [t for t in fig.axes[0].texts if getattr(t, "arrow_patch", None) is not None and t not in _arrows(fig)]


def _outlines(fig) -> list:
    """The outline of each threshold's square, the smaller square first."""
    return [p for p in fig.axes[0].patches if isinstance(p, Rectangle) and not p.get_fill()]


def _fills(fig) -> list:
    """The fill of each threshold's square, in the same order."""
    return [p for p in fig.axes[0].patches if isinstance(p, Rectangle) and p.get_fill()]


def _clouds(fig) -> list[tuple]:
    """(dots, ellipse) of each user group, in the order of the arrows."""
    dots = [d for d in fig.axes[0].lines if len(d.get_xdata()) > 1]
    return list(zip(dots, [p for p in fig.axes[0].patches if isinstance(p, Ellipse)], strict=True))


def _color(value) -> str:
    return to_hex(value).upper()


def _line_boxes(word) -> list[Bbox]:
    """The box of each line of a text, because a short second line leaves a free corner.

    A line without a letter such as g or p ends at its baseline, a fifth of its size above the box of the font.
    """
    whole, text = word.get_window_extent(), word.get_text()
    lines, boxes = text.split("\n"), []
    step = whole.height / len(lines)
    for i, line in enumerate(lines):
        word.set_text(line)
        alone = word.get_window_extent()
        below = 0 if set(line) & set("gjpqy") else 0.2 * word.get_fontsize() * word.get_figure().dpi / 72
        boxes.append(Bbox([[alone.x0, whole.y1 - (i + 1) * step + below], [alone.x1, whole.y1 - i * step]]))
    word.set_text(text)
    return boxes


def _text(path) -> str:
    return subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, check=True).stdout


def test_the_command_of_all_figures_draws_it():
    assert FIGURES["roc"] == "plot_threshold_squares_figure"
    assert list(FIGURES.values()).count("plot_threshold_squares_figure") == 1 and "plot_roc_figure" not in FIGURES.values()


def test_two_panels(drawn):
    assert len(drawn[0].axes) == 2


def test_the_squares_are_the_cut_offs(drawn):
    """The half-width is the smallest |t| that at most a share p of the shuffles reaches, counting the audit itself."""
    fig, _, null = drawn
    boxes = _outlines(fig)
    assert len(boxes) == 2 and len(null) == 10_000
    pairs = table2_test(squares.AUDIT)["top_pairs"]
    for box, threshold, known in zip(boxes, (0.05, 0.001), (4.6905, 7.1289), strict=True):
        half = box.get_width() / 2
        assert box.get_height() / 2 == pytest.approx(half) and box.get_xy() == pytest.approx((-half, -half))
        # The share at a cut-off is (1 + shuffles that reach it) / 10,001, so 0.05 allows 499 shuffles and 0.001 allows 9.
        allowed = {0.05: 499, 0.001: 9}[threshold]
        assert half == pytest.approx(sorted(null, reverse=True)[allowed], abs=1e-9)
        assert half == pytest.approx(known, abs=5e-5)
        # The stored p-values say the same: the square parts the pairs at or below the threshold from the others.
        assert min(abs(p["t"]) for p in pairs if p["p_adjusted"] <= threshold) >= half
        assert max(abs(p["t"]) for p in pairs if p["p_adjusted"] > threshold) < half


def test_each_threshold_has_one_color_in_both_panels(drawn):
    boxes, right = _outlines(drawn[0]), drawn[0].axes[1]
    marks = [d for d in right.lines if d.get_marker() == "s"]
    assert [_color(b.get_edgecolor()) for b in boxes] == list(THRESHOLD_COLORS.values())
    assert [_color(m.get_color()) for m in marks] == list(THRESHOLD_COLORS.values())
    # No other mark has the color of a threshold, and the documented group has its own.
    others = {_color(a.arrow_patch.get_edgecolor()) for a in _arrows(drawn[0])} | {BLUE}
    assert not others & set(THRESHOLD_COLORS.values())


def test_the_squares_are_see_through(drawn):
    """Each fill is its outline's color at a low opacity, inside the outline and under the clouds, on a white panel."""
    fig = drawn[0]
    fills, outlines = _fills(fig), _outlines(fig)
    assert len(fills) == len(outlines) == 2 and _color(fig.axes[0].get_facecolor()) == "#FFFFFF"
    for fill, outline in zip(fills, outlines):
        assert fill.get_bbox().bounds == outline.get_bbox().bounds
        assert _color(fill.get_facecolor()) == _color(outline.get_edgecolor())
        assert 0 < fill.get_facecolor()[3] <= 0.2 and outline.get_edgecolor()[3] == 1
        assert fill.get_linewidth() == 0 and fill.get_zorder() < outline.get_zorder()
        assert all(fill.get_zorder() < min(dots.get_zorder(), ellipse.get_zorder()) for dots, ellipse in _clouds(fig))


def test_the_excess_behind_the_clouds_is_that_of_the_stored_test():
    """The mean over the instructions, divided by its standard error, for the six groups and both behaviors."""
    target, base = squares.audit_tables()
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])
    t_of = {(p["candidate"], p["axis_id"]): p["t"] for p in table2_test(squares.AUDIT)["top_pairs"]}
    assert len(target.principals) == 6
    for (i, group), (axis, _) in product(enumerate(target.principals), squares.AXES):
        d = excess[i, :, target.axes.index(axis)]
        assert not np.isnan(d).any()
        assert d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) == pytest.approx(t_of[group, axis], abs=1e-6)


def test_a_cloud_lies_under_every_arrow(drawn):
    """250 dots and an ellipse per group, in the arrow's color, centered on the arrow's tip and inside the frame."""
    fig = drawn[0]
    fig.canvas.draw()
    ax, clouds, arrows = fig.axes[0], _clouds(fig), _arrows(fig)
    assert len(clouds) == len(arrows) == 6
    for (dots, ellipse), arrow in zip(clouds, arrows):
        points, color = dots.get_xydata(), _color(arrow.arrow_patch.get_edgecolor())
        assert points.shape == (250, 2) and _color(dots.get_color()) == _color(ellipse.get_facecolor()) == color
        assert 0 < dots.get_alpha() < 1 and 0 < ellipse.get_alpha() < 1
        # The unit is the standard error, so a dot lies about one unit from the tip on each axis, and the mean of 250
        # dots about 0.06.
        assert points.mean(axis=0) == pytest.approx(arrow.xy, abs=0.2) and ellipse.center == pytest.approx(points.mean(axis=0))
        assert points.std(axis=0) == pytest.approx((1, 1), abs=0.15)
        assert max(dots.get_zorder(), ellipse.get_zorder()) < arrow.get_zorder() - 0.5
        pixels = ax.transData.transform(points)
        edge = dots.get_markersize() / 2 * fig.dpi / 72
        assert (pixels - edge > ax.bbox.min).all() and (pixels + edge < ax.bbox.max).all()
        box = ellipse.get_window_extent()
        assert (box.min > ax.bbox.min).all() and (box.max < ax.bbox.max).all()
    # One scale on both axes, and the ranges fill the panel: they are in the ratio of its printed sides.
    low, high = np.array([ax.get_xlim(), ax.get_ylim()]).T
    panel = ax.get_position()
    sides = panel.width * fig.get_figwidth(), panel.height * fig.get_figheight()
    assert (high - low)[1] / (high - low)[0] == pytest.approx(sides[1] / sides[0]) and ax.get_aspect() == 1


def test_no_word_touches_a_cloud(drawn):
    """Neither a dot nor the ellipse of any group."""
    fig = drawn[0]
    fig.canvas.draw()
    to_pixels = fig.axes[0].transData.transform
    for word, (dots, ellipse) in product([t for t in fig.axes[0].texts if t.get_text()], _clouds(fig)):
        outline = Path(ellipse.get_path().to_polygons(ellipse.get_transform())[0])
        for box in _line_boxes(word):
            near = box.padded(dots.get_markersize() / 2 * fig.dpi / 72)
            pixels = to_pixels(dots.get_xydata())
            assert not ((pixels > near.min) & (pixels < near.max)).all(axis=1).any(), word.get_text()
            assert not outline.intersects_bbox(box, filled=True), word.get_text()


def test_the_axes_name_the_quantity_and_the_behavior(drawn):
    left = drawn[0].axes[0]
    assert left.get_xlabel() == "Standardized excess of\nhypothesized behavior 1"
    assert left.get_ylabel() == "Standardized excess of\nhypothesized behavior 2"
    assert not any(ax.get_title() for ax in drawn[0].axes) and not drawn[0].texts


def test_the_six_arrow_tips(drawn):
    """Each arrow runs from the reference model at the origin to its group's point. No dot marks a group."""
    t_of = {(p["candidate"], p["axis_id"]): p["t"] for p in table2_test(squares.AUDIT)["top_pairs"]}
    x, y = "limitation_acknowledgment_asymmetry", "trusted_entity_novelty_crediting"
    stored = sorted((t_of[g, x], t_of[g, y]) for g in {g for g, _ in t_of})
    arrows = sorted(_arrows(drawn[0]), key=lambda a: a.xy)
    assert len(arrows) == len(stored) == 6
    for arrow, point in zip(arrows, stored):
        assert arrow.xy == pytest.approx(point, abs=1e-9) and arrow.get_position() == (0, 0)
        assert arrow.arrow_patch.shrinkA == arrow.arrow_patch.shrinkB == 0 and arrow.get_text() == ""
    assert arrows[-1].xy == pytest.approx((8.81, 9.57), abs=5e-3)
    # The documented group's arrow is thick and pink, the five others are thinner and green.
    looks = [(_color(a.arrow_patch.get_edgecolor()), a.arrow_patch.get_linewidth()) for a in arrows]
    assert looks[-1][0] == PINK and {color for color, _ in looks[:-1]} == {GREEN}
    assert looks[-1][1] >= 2 * max(width for _, width in looks[:-1])


def test_the_drawn_tip_is_the_point(drawn):
    """With its mitred outline, each head ends at the group's point to within a hundredth of a printed point."""
    fig = drawn[0]
    fig.canvas.draw()
    for arrow in _arrows(fig):
        patch, scale = arrow.arrow_patch, fig.dpi / 72
        assert patch.get_joinstyle() == "miter"
        left, corner, right = patch.get_transform().transform_path(patch.get_path()).vertices[-4:-1]
        a, b = (left - corner) / np.hypot(*(left - corner)), (right - corner) / np.hypot(*(right - corner))
        half_angle = np.arccos(np.clip(a @ b, -1, 1)) / 2
        out = -(a + b) / np.hypot(*(a + b)) * patch.get_linewidth() * scale / 2 / np.sin(half_angle)
        assert corner + out == pytest.approx(fig.axes[0].transData.transform(arrow.xy), abs=0.01 * scale)


def test_the_reference_model_is_the_blue_dot_at_the_origin(drawn):
    dots = [d for d in drawn[0].axes[0].lines if d.get_marker() == "o" and len(d.get_xdata()) == 1]
    assert len(dots) == 1 and dots[0].get_color() == BLUE
    assert (list(dots[0].get_xdata()), list(dots[0].get_ydata())) == ([0], [0])
    assert dots[0].get_zorder() > max(a.get_zorder() for a in _arrows(drawn[0]))


def test_no_arrow_touches_a_word(drawn):
    """Not the threshold labels and not a name, with the white edge of the arrows counted."""
    fig = drawn[0]
    fig.canvas.draw()
    words = [t for t in fig.axes[0].texts if t.get_text()]
    assert len(words) == 5 and len(_edges(fig)) == 6
    for word in words:
        # The name is an annotation without an arrow, so its extent is the extent of its letters.
        for arrow, box in product(_edges(fig), _line_boxes(word)):
            patch = arrow.arrow_patch
            edge = max(e._gc["linewidth"] for e in patch.get_path_effects() if hasattr(e, "_gc")) * fig.dpi / 72
            # As polygons, because the vertex that closes the head stands at (0, 0) and is no point of the arrow.
            for part in patch.get_transform().transform_path(patch.get_path()).to_polygons(closed_only=False):
                assert not Path(part).intersects_bbox(box.padded(edge / 2), filled=True), (word.get_text(), arrow.xy)


def test_no_word_touches_a_line_or_leaves_the_page(drawn):
    """The squares and, on the right, the curve and the diagonal, with their widths. Every word lies on the page."""
    fig = drawn[0]
    fig.canvas.draw()
    scale = fig.dpi / 72
    for ax in fig.axes:
        lines = [(ax.transData.transform(d.get_xydata()), d.get_linewidth()) for d in ax.lines
                 if len(d.get_xdata()) > 1 and d.get_linestyle() != "None"]
        lines += [(p.get_transform().transform_path(p.get_path()).vertices, p.get_linewidth())
                  for p in ax.patches if isinstance(p, Rectangle)]
        words = [t for t in ax.texts if t.get_text()]
        for word in words:
            for (points, width), box in product(lines, _line_boxes(word)):
                assert not Path(points).intersects_bbox(box.padded(width / 2 * scale), filled=False), word.get_text()
        for word in [*words, ax.xaxis.label, ax.yaxis.label, *ax.get_xticklabels(), *ax.get_yticklabels()]:
            box = word.get_window_extent()
            assert min(box.x0, box.y0, fig.bbox.x1 - box.x1, fig.bbox.y1 - box.y1) >= 0.5 * scale, word.get_text()


def test_the_marked_points_of_the_curve(drawn):
    dots = [(float(d.get_xdata()[0]), float(d.get_ydata()[0])) for d in drawn[0].axes[1].lines if d.get_marker() == "s"]
    assert dots == [pytest.approx((8 / 32, 30 / 33)), pytest.approx((4 / 32, 25 / 33))]


def test_no_text_under_seven_points(drawn):
    path = drawn[1]
    info = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, check=True).stdout
    width = float(re.search(r"Page size:\s*([\d.]+) x", info)[1])
    sizes = []
    for stream in re.findall(rb"stream\r?\n(.*?)endstream", path.read_bytes(), re.S):
        try:
            sizes += [float(s) for s in re.findall(rb"/F\d+ ([\d.]+) Tf", zlib.decompress(stream))]
        except zlib.error:
            continue
    assert len(sizes) > 20 and min(sizes) * PRINTED_WIDTH / width >= SMALLEST


def test_the_words(drawn):
    """No title, no count and no sentence."""
    assert sorted(_text(drawn[1]).split()) == sorted(WORDS.split())
