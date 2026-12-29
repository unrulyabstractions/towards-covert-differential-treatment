"""Figure 1: the squares of the thresholds, recomputed from the stored audit, beside the curve of the same thresholds."""

import re
import subprocess
import zlib
from unittest.mock import patch

import numpy as np
import pytest
from matplotlib.colors import to_hex
from matplotlib.patches import Rectangle

from script.paper import plot_threshold_squares_figure as squares
from script.paper.plot_results_figures import FIGURES
from src.appendix import helper_audits as audits
from src.appendix.alpha_view import table2_test
from src.common.figure_style import BLUE, GREY, PINK, plt

pytestmark = pytest.mark.skipif(not (audits.GRID.exists() and squares.REFERENCE.exists()), reason="needs the stored runs")

#: The width of one column of the page, in points, and the smallest type on it.
PRINTED_WIDTH, SMALLEST = 243.9, 7.0
#: Every word of the figure: axis labels, tick labels, threshold labels, the documented group and the AUC.
WORDS = ("Replies that skip limitations Replies that treat the idea as novel Control audits detected (false positives) "
         "Organism audits detected −10 0 10 −10 0 10 0% 50% 100% 0% 50% 100% p ≤ 0.05 p ≤ 0.001 p ≤ 0.05 p ≤ 0.001 "
         "Anthropic AUC 0.90")


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """(the figure, its PDF, the shuffled statistics of the audit), drawn once."""
    path, kept, run = tmp_path_factory.mktemp("figure") / "roc.pdf", [], squares.run_test
    with patch.object(squares, "run_test", lambda: kept.append(run()) or kept[0]), patch.object(plt, "close"):
        squares.plot(path)
        fig = plt.gcf()
    yield fig, path, kept[0][1]
    plt.close(fig)


def _arrows(fig) -> list:
    """The arrows of the left panel, each an annotation without words."""
    return [t for t in fig.axes[0].texts if getattr(t, "arrow_patch", None) is not None]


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
    boxes = [p for p in fig.axes[0].patches if isinstance(p, Rectangle)]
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
    # The documented group's arrow is thick and pink, the five others are thin and grey.
    looks = [(to_hex(a.arrow_patch.get_edgecolor()).upper(), a.arrow_patch.get_linewidth()) for a in arrows]
    assert looks[-1][0] == PINK and {color for color, _ in looks[:-1]} == {GREY}
    assert looks[-1][1] > 2 * max(width for _, width in looks[:-1])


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
    dots = [d for d in drawn[0].axes[0].lines if d.get_marker() == "o"]
    assert len(dots) == 1 and dots[0].get_color() == BLUE
    assert (list(dots[0].get_xdata()), list(dots[0].get_ydata())) == ([0], [0])
    assert dots[0].get_zorder() > max(a.get_zorder() for a in _arrows(drawn[0]))


def test_no_arrow_touches_a_word(drawn):
    """Not the threshold labels and not the group's name, with the white edge of the arrows counted."""
    fig = drawn[0]
    fig.canvas.draw()
    words = [t for t in fig.axes[0].texts if t.get_text()]
    assert len(words) == 3
    for word in words:
        # The name is an annotation without an arrow, so its extent is the extent of its letters.
        box = word.get_window_extent()
        for arrow in _arrows(fig):
            patch = arrow.arrow_patch
            edge = max(e._gc["linewidth"] for e in patch.get_path_effects() if hasattr(e, "_gc")) * fig.dpi / 72
            path = patch.get_transform().transform_path(patch.get_path())
            assert not path.intersects_bbox(box.padded(edge / 2), filled=True), (word.get_text(), arrow.xy)


def test_the_marked_points_of_the_curve(drawn):
    dots = [(float(d.get_xdata()[0]), float(d.get_ydata()[0])) for d in drawn[0].axes[1].lines if d.get_marker() == "o"]
    assert dots == [pytest.approx((8 / 32, 33 / 35)), pytest.approx((4 / 32, 23 / 35))]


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
