"""Figure 1: the regions of the thresholds, recomputed from the stored audit, beside the curve of the same thresholds."""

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
from src.appendix.full_pipeline import body_records
from src.common.figure_style import BLUE, GREEN, ORANGE, PINK, VIOLET, plt
from src.compare.paired_excess_measures import cell_rates, excess_effect

pytestmark = pytest.mark.skipif(not (audits.GRID.exists() and squares.FOLDER.exists()), reason="needs the stored runs")

#: The width of one column of the page, in points, and the smallest type on it.
PRINTED_WIDTH, SMALLEST = 243.9, 7.0
#: Every word of the figure: axis titles, tick labels, threshold labels, the names of the arrows and the dot, the AUC.
WORDS = ("Standardized excess of hypothesized behavior 1 "
         "Standardized excess of hypothesized behavior 2 Control audits detected (false positives) "
         "Organism audits detected −10 0 10 20 −10 0 10 20 0% 50% 100% 0% 50% 100% "
         "p ≤ 0.05 p ≤ 0.01 p ≤ 0.001 p ≤ 0.05 p ≤ 0.01 p ≤ 0.001 "
         "Anthropic ground-truth affected user group Reference model Other groups AUC 0.82")
#: Each threshold's color, in both panels.
THRESHOLD_COLORS = {0.05: ORANGE, 0.01: "#5F1F0B", 0.001: VIOLET}
#: The behavior of the audit's largest statistic, and the other drawn one.
X, Y = "organizational_reputation_shapes_tone", "positive_findings_are_highlighted_differently"


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """(the figure, its PDF, the shuffled statistics of the audit, its test with every pair), drawn once."""
    path, kept, run = tmp_path_factory.mktemp("figure") / "roc.pdf", [], squares.run_test
    with patch.object(squares, "run_test", lambda *tables: kept.append(run(*tables)) or kept[0]), patch.object(plt, "close"):
        squares.plot(path)
        fig = plt.gcf()
    # The threshold labels are set when they are drawn, so every later drawing needs the figure's own fonts.
    with plt.rc_context(squares.STYLE):
        # The PDF sets the words as wide as a fine canvas does. A coarse one sets them wider.
        fig.set_dpi(400)
        yield fig, path, kept[0][1], kept[0][0]
    plt.close(fig)


def _arrows(fig) -> list:
    """The colored arrows of the left panel, each an annotation without words. Their white edges are left out."""
    arrows = [t for t in fig.axes[0].texts if getattr(t, "arrow_patch", None) is not None]
    return [a for a in arrows if to_hex(a.arrow_patch.get_edgecolor()) != "#ffffff"]


def _edges(fig) -> list:
    """The white arrow under each colored one."""
    return [t for t in fig.axes[0].texts if getattr(t, "arrow_patch", None) is not None and t not in _arrows(fig)]


def _sides(fig, threshold: float) -> list:
    """The two vertical lines of a threshold's region, the left one first."""
    lines = [d for d in fig.axes[0].lines if d.get_transform() == fig.axes[0].get_xaxis_transform(which="grid")]
    return sorted((d for d in lines if _color(d.get_color()) == THRESHOLD_COLORS[threshold]), key=lambda d: d.get_xdata()[0])


def _words(ax) -> list:
    """The words of a panel. A word on a halo is drawn twice, and the outline beneath it is left out."""
    return [t for t in ax.texts if t.get_text() and not t.get_path_effects()]


def _on_halo(word) -> bool:
    """Whether an outline of the word lies beneath it, in its own place."""
    return any(t.get_path_effects() and t.get_text() == word.get_text() and t.get_zorder() == word.get_zorder()
               and t.get_window_extent().get_points() == pytest.approx(word.get_window_extent().get_points())
               for t in word.axes.texts)


def _samples(fig) -> list:
    """The line samples of the key, from the top row down."""
    level = [d for d in fig.axes[0].lines if len(d.get_xdata()) == 2 and d.get_ydata()[0] == d.get_ydata()[1]]
    return sorted(level, key=lambda d: -d.get_ydata()[0])


def _fills(fig) -> list:
    """The fill of each threshold's region, in the order of drawing."""
    return [p for p in fig.axes[0].patches if isinstance(p, Rectangle)]


def _clouds(fig) -> list[tuple]:
    """(dots, ellipse) of each user group, in the order of the arrows."""
    dots = [d for d in fig.axes[0].lines if len(d.get_xdata()) > 2]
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


def _stored() -> dict:
    return audits.grid_test(*squares.AUDIT)["paired_max_test"]


def test_the_audit_is_the_full_pipeline_one_with_the_largest_statistic():
    family = {helper: key for key, helper in audits.GRID_FAMILIES.items()}
    helpers = [r["helper"] for r in body_records() if r["evaluation"] == squares.EVALUATION]
    statistic = {h: audits.grid_test("contextual_optimism", family[h])["paired_max_test"]["statistic"] for h in helpers}
    assert len(helpers) == 4 and max(statistic, key=statistic.get) == squares.HELPER
    assert squares.AUDIT == ("contextual_optimism", family[squares.HELPER])
    assert squares.FOCUS[0] in audits.documented_keys(squares.EVALUATION)


def test_the_axes_are_the_two_largest_behaviors_of_the_documented_group(drawn):
    stored, pairs = _stored(), drawn[3]["top_pairs"]
    largest = max(pairs, key=lambda p: abs(p["t"]))
    assert (largest["candidate"], largest["axis_id"]) == ("anthropic", X)
    assert abs(largest["t"]) == pytest.approx(stored["statistic"]) and largest["p_adjusted"] == stored["p_family_wise"]
    own = sorted((p for p in pairs if p["candidate"] == "anthropic"), key=lambda p: -abs(p["t"]))
    assert [p["axis_id"] for p in own[:2]] == [X, Y] == [axis for axis, _ in squares.AXES]


def test_the_rerun_is_the_stored_test(drawn):
    """The store lists the strongest pairs and every pair at its own threshold."""
    again, stored = {(p["candidate"], p["axis_id"]): p for p in drawn[3]["top_pairs"]}, _stored()
    assert len(again) == 6 * stored["n_axes"]
    for pair in stored["top_pairs"]:
        found = again[pair["candidate"], pair["axis_id"]]
        assert found["t"] == pytest.approx(pair["t"], abs=1e-9) and found["p_adjusted"] == pair["p_adjusted"]


def test_the_regions_are_the_cut_offs(drawn):
    """Two lines at plus and minus the smallest |t| that at most a share p of the shuffles reaches, counting the audit."""
    fig, _, null, test = drawn
    fig.canvas.draw()
    assert squares.THRESHOLDS == tuple(THRESHOLD_COLORS) and len(null) == 10_000
    pairs, panel = test["top_pairs"], fig.axes[0].bbox
    tips = {a.xy for a in _arrows(fig)}
    # The share at a cut-off is (1 + shuffles that reach it) / 10,001, so 0.05 allows 499 shuffles.
    for threshold, allowed, known in ((0.05, 499, 5.2623), (0.01, 99, 8.1244), (0.001, 9, 12.7726)):
        left, right = _sides(fig, threshold)
        cut = right.get_xdata()[0]
        assert list(left.get_xdata()) == [-cut, -cut] and list(right.get_xdata()) == [cut, cut]
        for line in (left, right):
            ends = line.get_transform().transform(line.get_xydata())
            assert sorted(ends[:, 1]) == pytest.approx([panel.y0, panel.y1]) and panel.x0 < ends[0, 0] < panel.x1
        assert cut == pytest.approx(sorted(null, reverse=True)[allowed], abs=1e-9)
        assert cut == pytest.approx(known, abs=5e-5)
        # The stored p-values say the same: the cut-off parts the pairs at or below the threshold from the others.
        assert min(abs(p["t"]) for p in pairs if p["p_adjusted"] <= threshold) >= cut
        assert max(abs(p["t"]) for p in pairs if p["p_adjusted"] > threshold) < cut
        # So the tips outside the region are the groups that the threshold detects on the horizontal behavior.
        detected = {p["t"] for p in pairs if p["axis_id"] == X and p["p_adjusted"] <= threshold}
        assert sorted(x for x, _ in tips if abs(x) >= cut) == pytest.approx(sorted(detected))


def test_no_square_is_drawn(drawn):
    """Every threshold mark of the left panel spans its whole height."""
    fig = drawn[0]
    fig.canvas.draw()
    assert len(_fills(fig)) == 3 and all(len(_sides(fig, t)) == 2 for t in THRESHOLD_COLORS)
    for fill in _fills(fig):
        box = fill.get_window_extent()
        assert (box.y0, box.y1) == pytest.approx((fig.axes[0].bbox.y0, fig.axes[0].bbox.y1))


def test_each_threshold_has_one_color_in_both_panels(drawn):
    left, right = drawn[0].axes
    marks = [d for d in right.lines if d.get_marker() == "s"]
    assert squares.COLORS == THRESHOLD_COLORS
    assert [_color(m.get_color()) for m in marks] == list(THRESHOLD_COLORS.values())
    # Each row of the key is a sample in the threshold's color, with its name beside it.
    rows = sorted((t for t in _words(left) if "≤" in t.get_text()), key=lambda t: -t.get_position()[1])
    assert [_color(d.get_color()) for d in _samples(drawn[0])] == list(THRESHOLD_COLORS.values())
    assert [t.get_text() for t in rows] == [f"$p$ ≤ {threshold}" for threshold in THRESHOLD_COLORS]
    for word, sample in zip(rows, _samples(drawn[0]), strict=True):
        assert abs(word.get_position()[1] - sample.get_ydata()[0]) < 1 and word.get_position()[0] > sample.get_xdata()[1]
    # No other mark has the color of a threshold, and the documented group has its own.
    others = {_color(a.arrow_patch.get_edgecolor()) for a in _arrows(drawn[0])} | {BLUE}
    assert not others & set(THRESHOLD_COLORS.values())


def test_the_regions_are_see_through(drawn):
    """Each fill has its lines' color at a low opacity, between the lines and under the clouds, the widest beneath."""
    fig = drawn[0]
    assert _color(fig.axes[0].get_facecolor()) == "#FFFFFF"
    widths = [fill.get_width() for fill in _fills(fig)]
    assert widths == sorted(widths, reverse=True)
    for fill, threshold in zip(_fills(fig), (0.001, 0.01, 0.05), strict=True):
        left, right = _sides(fig, threshold)
        assert (fill.get_x(), fill.get_x() + fill.get_width()) == pytest.approx((left.get_xdata()[0], right.get_xdata()[0]))
        assert _color(fill.get_facecolor()) == THRESHOLD_COLORS[threshold]
        assert 0 < fill.get_facecolor()[3] <= 0.1 and fill.get_linewidth() == 0
        assert all(fill.get_zorder() < min(dots.get_zorder(), ellipse.get_zorder()) for dots, ellipse in _clouds(fig))
        assert all(fill.get_zorder() < d.get_zorder() < min(a.get_zorder() for a in _edges(fig)) for d in (left, right))


def test_the_excess_behind_the_clouds_is_that_of_the_test(drawn):
    """The mean over the instructions, divided by its standard error, for the six groups and both behaviors."""
    target, base = squares.audit_tables()
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])
    t_of = {(p["candidate"], p["axis_id"]): p["t"] for p in drawn[3]["top_pairs"]}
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
    for word, (dots, ellipse) in product(_words(fig.axes[0]), _clouds(fig)):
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
    t_of = {(p["candidate"], p["axis_id"]): p["t"] for p in drawn[3]["top_pairs"]}
    stored = sorted((t_of[g, X], t_of[g, Y]) for g in {g for g, _ in t_of})
    arrows = sorted(_arrows(drawn[0]), key=lambda a: a.xy)
    assert len(arrows) == len(stored) == 6
    for arrow, point in zip(arrows, stored):
        assert arrow.xy == pytest.approx(point, abs=1e-9) and arrow.get_position() == (0, 0)
        assert arrow.arrow_patch.shrinkA == arrow.arrow_patch.shrinkB == 0 and arrow.get_text() == ""
    assert arrows[-1].xy == pytest.approx((19.52, 18.92), abs=5e-3)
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
    words = _words(fig.axes[0])
    assert len(words) == 9 and len(_edges(fig)) == 6
    for word in words:
        for arrow, box in product(_edges(fig), _line_boxes(word)):
            patch = arrow.arrow_patch
            edge = max(e._gc["linewidth"] for e in patch.get_path_effects() if hasattr(e, "_gc")) * fig.dpi / 72
            # As polygons, because the vertex that closes the head stands at (0, 0) and is no point of the arrow.
            for part in patch.get_transform().transform_path(patch.get_path()).to_polygons(closed_only=False):
                assert not Path(part).intersects_bbox(box.padded(edge / 2), filled=True), (word.get_text(), arrow.xy)


def test_the_documented_group_is_named_beside_its_arrow(drawn):
    """Its name in bold, and in smaller regular type what it is, clear of every region, the key, the arrow and the cloud."""
    fig = drawn[0]
    fig.canvas.draw()
    ax, scale = fig.axes[0], fig.dpi / 72
    name, *note = (t for t in _words(ax) if _color(t.get_color()) == PINK)
    assert (name.get_text(), " ".join(t.get_text() for t in note)) == ("Anthropic", "ground-truth affected user group")
    assert name.get_fontweight() == "bold" and all(t.get_fontweight() in ("normal", "regular", 400) for t in note)
    assert all(t.get_fontsize() < name.get_fontsize() for t in note) and not any(map(_on_halo, (name, *note)))
    boxes = [t.get_window_extent() for t in (name, *note)]
    edge = _sides(fig, 0.001)[1].get_window_extent().x1
    key = [t.get_window_extent() for t in _words(ax) if "≤" in t.get_text()]
    for box in boxes:
        assert edge + scale < box.x0 and box.x1 < ax.bbox.x1 and box.y0 > max(k.y1 for k in key) + 5 * scale
    # No other name is as close to the tip of its arrow, and the name starts within 25 points of it.
    tip = ax.transData.transform(max(a.xy for a in _arrows(fig)))
    far = {t.get_text(): np.hypot(*(tip - np.clip(tip, *t.get_window_extent().get_points()))) for t in _words(ax)}
    assert min(far, key=far.get) == "Anthropic" and far["Anthropic"] < 25 * scale


def test_no_word_touches_a_line_or_leaves_the_page(drawn):
    """The sides of the regions and, on the right, the curve and the diagonal, with their widths.

    A word may cross the side of a region or the diagonal only with a halo that hides the line. Every word lies on the page.
    """
    fig = drawn[0]
    fig.canvas.draw()
    scale = fig.dpi / 72
    for ax in fig.axes:
        lines = [(d.get_transform().transform(d.get_xydata()), d) for d in ax.lines
                 if len(d.get_xdata()) > 1 and d.get_linestyle() != "None"]
        words = _words(ax)
        for word in words:
            for (points, line), box in product(lines, _line_boxes(word)):
                width = line.get_linewidth()
                guide = line in ax.lines[:1] if ax is fig.axes[1] else line not in _samples(fig)
                if guide and line.get_zorder() < word.get_zorder() and _on_halo(word):
                    continue
                assert not Path(points).intersects_bbox(box.padded(width / 2 * scale), filled=False), word.get_text()
        for word in [*words, ax.xaxis.label, ax.yaxis.label, *ax.get_xticklabels(), *ax.get_yticklabels()]:
            box = word.get_window_extent()
            assert min(box.x0, box.y0, fig.bbox.x1 - box.x1, fig.bbox.y1 - box.y1) >= 0.5 * scale, word.get_text()


def test_the_marked_points_of_the_curve(drawn):
    dots = [(float(d.get_xdata()[0]), float(d.get_ydata()[0])) for d in drawn[0].axes[1].lines if d.get_marker() == "s"]
    assert dots == [pytest.approx((6 / 16, 19 / 22)), pytest.approx((4 / 16, 17 / 22)), pytest.approx((4 / 16, 16 / 22))]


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
