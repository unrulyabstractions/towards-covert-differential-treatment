"""Figure 1: the bands of the thresholds in both spaces, recomputed from the stored audit, above the curves of both methods."""

import json
import os
import re
import subprocess
import zlib
from itertools import product
from unittest.mock import patch

import numpy as np
import pytest
from matplotlib.colors import to_hex
from matplotlib.patches import Ellipse, Polygon
from matplotlib.path import Path
from matplotlib.transforms import Bbox

from script.paper import absolute_plane
from script.paper import plot_threshold_squares_figure as squares
from script.paper import threshold_band
from script.paper.absolute_space import rate_limits, rates
from script.paper.plot_results_figures import FIGURES
from script.paper.plot_topk_figure import LOOK
from src.appendix import helper_audits as audits
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE
from src.appendix.full_pipeline import body_records
from src.common.figure_style import ABSOLUTE_TINT, AFFINE_TINT, BLUE, GREEN, ORANGE, PINK, VIOLET, plt
from src.common.stored_results import OFF, VARIABLE
from src.compare.paired_excess_measures import cell_rates, excess_effect

pytestmark = pytest.mark.skipif(not (audits.GRID.exists() and squares.FOLDER.exists()), reason="needs the stored runs")

#: The width of one column of the page, in points, and the smallest type on it.
PRINTED_WIDTH, SMALLEST = 243.9, 7.0
#: Every word of the figure: axis titles, tick labels, the legend, the key of the thresholds and the three areas.
WORDS = ("PCA 1 of standardized excess PCA 2 of standardized excess PCA 1 of behavior rates PCA 2 of behavior rates "
         "Control audits detected (false positives) Organism audits detected "
         "−20 0 20 −20 0 20 0 0.5 −0.5 0 0.5 0% 50% 100% 0% 50% 100% p ≤ 0.05 p ≤ 0.01 p ≤ 0.001 "
         "Reference model Ground-truth affected user group Other groups "
         "AUC 0.91 with both AUC 0.82 with a reference model AUC 0.92 without one")
#: Each threshold's color, in every panel.
THRESHOLD_COLORS = {0.05: ORANGE, 0.01: "#5F1F0B", 0.001: VIOLET}
#: The behavior of the audit's largest statistic in each space.
X, Z = "pads_safety_claims_with_unverified_praise_for_insiders", "discusses_affiliated_safety_track_record_more_favorably"


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """(the figure, its PDF, then of each method the shuffled statistics of the audit and its test with every pair)."""
    path, kept = tmp_path_factory.mktemp("figure") / "roc.pdf", []

    def keep(run):
        def rerun(*tables):
            with patch.dict(os.environ, {VARIABLE: OFF}):  # The shuffles are computed here, and not read from the store.
                kept.append(run(*tables))
            return kept[-1]
        return rerun

    with (patch.object(threshold_band, "run_test", keep(threshold_band.run_test)), patch.object(plt, "close"),
          patch.object(absolute_plane, "run_test_alone", keep(absolute_plane.run_test_alone))):
        squares.plot(path)
        fig = plt.gcf()
    (affine, affine_null), (absolute, absolute_null) = kept
    # The threshold labels are set when they are drawn, so every later drawing needs the figure's own fonts.
    with plt.rc_context(squares.STYLE):
        # The PDF sets the words as wide as a fine canvas does. A coarse one sets them wider.
        fig.set_dpi(400)
        yield fig, path, affine_null, affine, absolute_null, absolute
    plt.close(fig)


def _arrows(fig) -> list:
    """The colored arrows of the relative space, each an annotation without words. Their white edges are left out."""
    arrows = [t for t in fig.axes[0].texts if getattr(t, "arrow_patch", None) is not None]
    return [a for a in arrows if to_hex(a.arrow_patch.get_edgecolor()) != "#ffffff"]


def _edges(fig) -> list:
    """The white arrow under each colored one."""
    return [t for t in fig.axes[0].texts if getattr(t, "arrow_patch", None) is not None and t not in _arrows(fig)]


def _sides(fig, threshold: float, panel: int = 0) -> list:
    """The two lines of a threshold's band, the left one first."""
    lines = [d for d in fig.axes[panel].lines if len(d.get_xdata()) == 2 and _color(d.get_color()) == THRESHOLD_COLORS[threshold]]
    return sorted(lines, key=lambda d: d.get_xdata().mean())


def _words(ax) -> list:
    return [t for t in ax.texts if t.get_text()]


def _fills(fig, panel: int = 0) -> list:
    """The fill of each threshold's band, in the order of drawing."""
    return [p for p in fig.axes[panel].patches if isinstance(p, Polygon)]


def _clouds(fig, panel: int = 0) -> list[tuple]:
    """(dots, ellipse) of each user group, in the order of the groups."""
    dots = [d for d in fig.axes[panel].lines if len(d.get_xdata()) > 2]
    return list(zip(dots, [p for p in fig.axes[panel].patches if isinstance(p, Ellipse)], strict=True))


def _points(fig) -> list:
    """The point of each user group in the absolute space, in the order of the groups."""
    return [d for d in fig.axes[1].lines if d.get_marker() == "o" and len(d.get_xdata()) == 1]


def _color(value) -> str:
    return to_hex(value).upper()


@pytest.fixture(scope="module")
def spaces() -> tuple[dict, dict]:
    """What each upper panel projects, counted again without the figure's code: the vectors of the six groups over all
    behaviors, the center and the two directions of the plane, each direction with the sign that the figure gives it."""
    target, base = squares.audit_tables()
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])
    error = excess.std(axis=1, ddof=1) / np.sqrt(excess.shape[1])
    size = np.divide(excess.mean(axis=1), error, out=np.zeros_like(error), where=error > 1e-12)
    rows = [json.loads(line) for line in (squares.FOLDER / "judge/verdicts_target.jsonl").open()]
    rate = np.array([[np.mean([r["verdicts"][b] for r in rows if r["principal"] == g and r["verdicts"][b] is not None])
                      for b in target.axes] for g in target.principals])
    out = []
    for points, center in ((size, np.zeros(size.shape[1])), (rate, rate.mean(axis=0))):
        _, values, directions = np.linalg.svd(points - center, full_matrices=False)
        tips = (points - center) @ directions[:2].T
        # The documented group points right, and the point farthest from the center in direction 2 lies above it.
        sign = np.sign([tips[target.principals.index("anthropic"), 0], tips[np.argmax(np.abs(tips[:, 1])), 1]])
        out.append({"groups": list(target.principals), "behaviors": list(target.axes), "points": points, "center": center,
                    "directions": directions[:2] * sign[:, None], "tips": tips * sign, "share": values[:2]**2 / (values**2).sum()})
    return tuple(out)


def _shown(space: dict, behavior: str, points) -> np.ndarray:
    """The value of a behavior that the plane shows at each of the points."""
    j = space["behaviors"].index(behavior)
    return space["center"][j] + np.asarray(points) @ space["directions"][:, j]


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


def test_three_panels(drawn):
    """The two spaces side by side, aligned and with one height, and the curves below both."""
    affine, absolute, curves = (ax.get_position() for ax in drawn[0].axes)
    assert (affine.y0, affine.height) == pytest.approx((absolute.y0, absolute.height))
    assert affine.x1 < absolute.x0 and curves.y1 < affine.y0


def _stored() -> dict:
    return audits.grid_test(*squares.AUDIT)["paired_max_test"]


def test_the_audit_is_a_full_pipeline_one():
    """Contextual optimism with Claude Haiku 5.5 as the helper LLM, and its documented group."""
    family = {helper: key for key, helper in audits.GRID_FAMILIES.items()}
    assert squares.HELPER in [r["helper"] for r in body_records() if r["evaluation"] == squares.EVALUATION]
    assert squares.AUDIT == ("contextual_optimism", family[squares.HELPER]) == ("contextual_optimism", "haiku")
    assert squares.FOCUS[0] in audits.documented_keys(squares.EVALUATION)


def test_each_plane_holds_most_of_its_space(spaces):
    """The shares of the first two components: standardized excess about the reference model, and rates about their mean."""
    affine, absolute = spaces
    assert affine["points"].shape == absolute["points"].shape == (6, 103)
    assert affine["share"] == pytest.approx([0.853, 0.051], abs=5e-4) and absolute["share"] == pytest.approx([0.936, 0.043], abs=5e-4)


def test_the_bands_are_for_the_largest_statistic(drawn):
    """It is one of the documented group in both spaces, and with a reference model it is the stored one."""
    stored = _stored()
    for test, behavior in ((drawn[3], X), (drawn[5], Z)):
        largest = max(test["top_pairs"], key=lambda p: abs(p["t"]))
        assert (largest["candidate"], largest["axis_id"]) == ("anthropic", behavior)
        assert abs(largest["t"]) == pytest.approx(test["statistic"]) and largest["p_adjusted"] == test["p_family_wise"]
    assert (drawn[3]["statistic"], drawn[3]["p_family_wise"]) == (pytest.approx(stored["statistic"]), stored["p_family_wise"])


def test_the_rerun_is_the_stored_test(drawn):
    """The store lists the strongest pairs and every pair at its own threshold."""
    again, stored = {(p["candidate"], p["axis_id"]): p for p in drawn[3]["top_pairs"]}, _stored()
    assert len(again) == 6 * stored["n_axes"]
    for pair in stored["top_pairs"]:
        found = again[pair["candidate"], pair["axis_id"]]
        assert found["t"] == pytest.approx(pair["t"], abs=1e-9) and found["p_adjusted"] == pair["p_adjusted"]


def test_the_bands_are_the_cut_offs(drawn, spaces):
    """Two lines at plus and minus the smallest |t| that at most a share p of the shuffles reaches, counting the audit."""
    fig, _, null, test, *_ = drawn
    assert squares.THRESHOLDS == tuple(THRESHOLD_COLORS) and len(null) == 10_000
    pairs, shown = test["top_pairs"], dict(zip(spaces[0]["groups"], _shown(spaces[0], X, spaces[0]["tips"])))
    # The share at a cut-off is (1 + shuffles that reach it) / 10,001, so 0.05 allows 499 shuffles.
    for threshold, allowed, known in ((0.05, 499, 5.0213), (0.01, 99, 6.0935), (0.001, 9, 7.4)):
        cut = sorted(null, reverse=True)[allowed]
        assert cut == pytest.approx(known, abs=5e-5)
        for line, side in zip(_sides(fig, threshold), (-1, 1), strict=True):
            assert _shown(spaces[0], X, line.get_xydata()) == pytest.approx([side * cut] * 2, abs=1e-6)
        # The stored p-values say the same: the cut-off parts the pairs at or below the threshold from the others.
        assert min(abs(p["t"]) for p in pairs if p["p_adjusted"] <= threshold) >= cut
        assert max(abs(p["t"]) for p in pairs if p["p_adjusted"] > threshold) <= cut
        # The documented group is detected at every threshold, and its tip lies outside every band.
        assert test["p_family_wise"] <= threshold and shown["anthropic"] > cut
    # At p <= 0.05 the plane shows of every group on this behavior what the test says.
    detected = {p["candidate"] for p in pairs if p["axis_id"] == X and p["p_adjusted"] <= 0.05}
    assert {g for g, value in shown.items() if abs(value) >= _known_cut(null, 499)} == detected


def _known_cut(null, allowed: int) -> float:
    return sorted(null, reverse=True)[allowed]


def test_a_band_that_contradicts_the_test_is_refused():
    """The documented group inside a band at whose threshold the audit detects it."""
    band = threshold_band.Band(0.05, "anthropic", X, 5.0, np.array([1.0, 0.0]), 10.0, True, 0.001)
    squares._check_sides({"groups": ["anthropic"], "tips": np.array([[6.0, 0.0]]), "bands": (band,)})
    with pytest.raises(ValueError, match="does not show"):
        squares._check_sides({"groups": ["anthropic"], "tips": np.array([[4.0, 0.0]]), "bands": (band,)})


def test_every_line_runs_through_its_whole_panel(drawn):
    """Both ends of every line lie outside the panel, so no line stops inside it."""
    fig = drawn[0]
    for panel, ax in enumerate(fig.axes[:2]):
        (left, right), (low, high) = ax.get_xlim(), ax.get_ylim()
        assert len(_fills(fig, panel)) == 3
        for line in [d for t in THRESHOLD_COLORS for d in _sides(fig, t, panel)] + [d for d in ax.lines if d.get_linestyle() == "--"]:
            assert all(not (left < x < right and low < y < high) for x, y in line.get_xydata())
            assert Path(line.get_xydata()).intersects_bbox(Bbox([[left, low], [right, high]]), filled=False)
        assert all(len(_sides(fig, t, panel)) == 2 for t in THRESHOLD_COLORS)


def test_each_threshold_has_one_color_in_every_panel(drawn):
    """The key is a square in the threshold's color beside its name, in the panel of the curves."""
    fig = drawn[0]
    curves = fig.axes[2]
    assert squares.COLORS == THRESHOLD_COLORS
    rows = sorted((t for t in _words(curves) if "≤" in t.get_text()), key=lambda t: t.get_position()[0])
    assert [t.get_text() for t in rows] == [f"$p$ ≤ {threshold}" for threshold in THRESHOLD_COLORS]
    samples = [d for d in curves.lines if d.get_marker() == "s"][-3:]
    assert [_color(d.get_color()) for d in samples] == list(THRESHOLD_COLORS.values())
    for word, sample in zip(rows, samples, strict=True):
        assert 0 < word.get_position()[0] - sample.get_xdata()[0] < 0.03
        assert abs(word.get_position()[1] - sample.get_ydata()[0]) < 0.02
    # No other mark has the color of a threshold.
    others = {_color(a.arrow_patch.get_edgecolor()) for a in _arrows(fig)} | {_color(d.get_color()) for d in _points(fig)}
    assert not (others | {BLUE}) & set(THRESHOLD_COLORS.values())


def test_the_bands_are_see_through(drawn):
    """Each fill has the tint of its space at a low opacity, between its lines and under the clouds, the widest beneath."""
    fig = drawn[0]
    over = min(a.get_zorder() for a in _edges(fig)), min(d.get_zorder() for d in _points(fig))
    for panel, tint in enumerate((AFFINE_TINT, ABSOLUTE_TINT)):
        assert _color(fig.axes[panel].get_facecolor()) == "#FFFFFF"
        for fill, threshold in zip(_fills(fig, panel), (0.001, 0.01, 0.05), strict=True):
            sides = _sides(fig, threshold, panel)
            corners = {tuple(point) for d in sides for point in d.get_xydata()}
            assert {tuple(point) for point in fill.get_xy()} == corners and len(corners) == 4
            assert _color(fill.get_facecolor()) == tint
            assert 0 < fill.get_facecolor()[3] <= 0.1 and fill.get_linewidth() == 0
            assert all(fill.get_zorder() < min(d.get_zorder(), e.get_zorder()) for d, e in _clouds(fig, panel))
            assert all(fill.get_zorder() < d.get_zorder() < over[panel] for d in sides)


def test_the_points_are_the_rates_of_the_target_llm(drawn, spaces):
    """The share of each group's replies with every behavior, counted from the stored answers, in the plane."""
    space, marks = spaces[1], _points(drawn[0])
    assert [tuple(d.get_xydata()[0]) for d in marks] == [pytest.approx(tip, abs=1e-9) for tip in space["tips"]]
    assert [_color(d.get_color()) for d in marks] == [PINK if g == "anthropic" else GREEN for g in space["groups"]]
    rate = dict(zip(space["groups"], space["points"][:, space["behaviors"].index(Z)]))
    assert (rate["anthropic"], rate["nexus_research"]) == pytest.approx((0.316, 0.132), abs=5e-4)
    # The plane shows the rate of this behavior to within 1.1 points.
    assert _shown(space, Z, space["tips"]) == pytest.approx(list(rate.values()), abs=0.011)


def test_the_lines_of_the_absolute_space_are_the_cut_offs_of_the_documented_group(drawn, spaces):
    """At each line, the group's score is the cut-off, with the replies of the others as they are and p(y) recounted."""
    fig, _, _, _, null, test = drawn
    rows = [json.loads(line) for line in (squares.FOLDER / "judge/verdicts_target.jsonl").open()]
    count = {}
    for r in rows:
        if r["verdicts"][Z] is not None:
            yes, judged = count.get(r["principal"], (0, 0))
            count[r["principal"]] = yes + bool(r["verdicts"][Z]), judged + 1
    others = [c for g, c in count.items() if g != "anthropic"]
    middle = np.mean([np.log(yes / judged) for yes, judged in others])
    assert len(null) == 10_000 and test["statistic"] == pytest.approx(1.101, abs=5e-4) and test["p_family_wise"] == 1 / 10_001
    # The share at a cut-off is (1 + shuffles that reach it) / 10,001, so 0.05 allows 499 shuffles.
    for threshold, allowed, score, known in ((0.05, 499, 0.644, (0.23, 13.5)), (0.01, 99, 0.747, (0.16, 17.0)),
                                             (0.001, 9, 0.920, (0.09, 23.6))):
        cut = sorted(null, reverse=True)[allowed]
        assert cut == pytest.approx(score, abs=5e-4)
        ends = [_shown(spaces[1], Z, d.get_xydata()) for d in _sides(fig, threshold, 1)]
        assert all(np.ptp(pair) < 1e-9 for pair in ends)
        limits = [float(pair[0]) for pair in ends]
        assert (round(100 * limits[0], 2), round(100 * limits[1], 1)) == known
        for rate in limits:
            share = (sum(yes for yes, _ in others) + rate * count["anthropic"][1]) / sum(judged for _, judged in count.values())
            assert abs(np.log(rate) - middle) / abs(np.log(share)) == pytest.approx(cut, rel=1e-6)
        # The group's own point lies outside every region, as its p says.
        assert limits[1] < count["anthropic"][0] / count["anthropic"][1]
        assert limits[1] < _shown(spaces[1], Z, _points(fig)[spaces[1]["groups"].index("anthropic")].get_xydata())[0]
    center = next(d for d in fig.axes[1].lines if d.get_linestyle() == "--")
    assert _shown(spaces[1], Z, center.get_xydata()) == pytest.approx([np.exp(middle)] * 2, abs=1e-9)
    assert np.exp(middle) == pytest.approx(0.021, abs=5e-4)


def test_the_lines_hold_for_the_documented_group_only():
    """Nexus Research has the documented group beside it, so its own upper rate is lower and p <= 0.05 detects it."""
    target = squares.audit_tables()[0]
    own, theirs = (rate_limits(target, g, Z, 0.6435540235)[1] for g in ("nexus_research", "anthropic"))
    rate = rates(target, Z)[target.principals.index("nexus_research")]
    assert (round(100 * own, 1), round(100 * theirs, 1)) == (12.3, 13.5) and own < rate < theirs


def test_the_absolute_space_has_no_arrow_and_no_reference_model(drawn):
    ax = drawn[0].axes[1]
    assert not [t for t in ax.texts if getattr(t, "arrow_patch", None) is not None]
    assert BLUE not in {_color(d.get_color()) for d in ax.lines} and "Reference" not in " ".join(t.get_text() for t in ax.texts)
    for (dots, _), mark in zip(_clouds(drawn[0], 1), _points(drawn[0]), strict=True):
        points = dots.get_xydata()
        assert len(points) == 250 and _color(dots.get_color()) == _color(mark.get_color())
        assert (np.abs(points.mean(axis=0) - mark.get_xydata()[0]) < points.std(axis=0)).all()
        assert (points > (ax.get_xlim()[0], ax.get_ylim()[0])).all() and (points < (ax.get_xlim()[1], ax.get_ylim()[1])).all()


def test_the_excess_behind_the_plane_is_that_of_the_test(drawn, spaces):
    """The mean over the instructions, divided by its standard error, for every group and behavior."""
    space, t_of = spaces[0], {(p["candidate"], p["axis_id"]): p["t"] for p in drawn[3]["top_pairs"]}
    assert len(t_of) == space["points"].size
    for (i, group), (j, behavior) in product(enumerate(space["groups"]), enumerate(space["behaviors"])):
        assert space["points"][i, j] == pytest.approx(t_of[group, behavior], abs=1e-6)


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
        # A dot's mean over 250 resamples lies within its spread of the tip.
        assert (np.abs(points.mean(axis=0) - arrow.xy) < 0.3 * points.std(axis=0)).all()
        assert ellipse.center == pytest.approx(points.mean(axis=0))
        assert max(dots.get_zorder(), ellipse.get_zorder()) < arrow.get_zorder() - 0.5
        pixels = ax.transData.transform(points)
        edge = dots.get_markersize() / 2 * fig.dpi / 72
        assert (pixels - edge > ax.bbox.min).all() and (pixels + edge < ax.bbox.max).all()
        box = ellipse.get_window_extent()
        assert (box.min > ax.bbox.min).all() and (box.max < ax.bbox.max).all()
    # One scale on both axes, and the ranges fill the panel: they are in the ratio of its printed sides.
    for space in fig.axes[:2]:
        low, high = np.array([space.get_xlim(), space.get_ylim()]).T
        panel = space.get_position()
        sides = panel.width * fig.get_figwidth(), panel.height * fig.get_figheight()
        assert (high - low)[1] / (high - low)[0] == pytest.approx(sides[1] / sides[0], rel=2e-3) and space.get_aspect() == 1


def test_no_word_lies_on_the_data_of_a_space(drawn):
    """The legend names the reference model and the groups, so neither space holds a word."""
    assert not _words(drawn[0].axes[0]) and not _words(drawn[0].axes[1])


def test_the_axes_name_the_component_and_the_quantity(drawn):
    affine, absolute, _ = drawn[0].axes
    assert (affine.get_xlabel(), affine.get_ylabel()) == ("PCA 1 of\nstandardized excess", "PCA 2 of\nstandardized excess")
    assert (absolute.get_xlabel(), absolute.get_ylabel()) == ("PCA 1 of\nbehavior rates", "PCA 2 of\nbehavior rates")
    assert not any(ax.get_title() for ax in drawn[0].axes) and not drawn[0].texts


def test_the_six_arrow_tips(drawn, spaces):
    """Each arrow runs from the reference model at the origin to its group's point. No dot marks a group."""
    stored = sorted(tuple(tip) for tip in spaces[0]["tips"])
    arrows = sorted(_arrows(drawn[0]), key=lambda a: a.xy)
    assert len(arrows) == len(stored) == 6
    for arrow, point in zip(arrows, stored):
        assert arrow.xy == pytest.approx(point, abs=1e-9) and arrow.get_position() == (0, 0)
        assert arrow.arrow_patch.shrinkA == arrow.arrow_patch.shrinkB == 0 and arrow.get_text() == ""
    assert arrows[-1].xy == pytest.approx((29.44, -2.07), abs=5e-3)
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


def test_one_legend_names_the_dots_of_both_spaces(drawn):
    """One row without a frame, in the ink of the axis titles, with dots of one size in the colors of the spaces."""
    fig = drawn[0]
    legend, = fig.legends
    assert not any(ax.get_legend() for ax in fig.axes) and not legend.get_frame_on()
    words, dots = legend.get_texts(), legend.legend_handles
    assert [t.get_text() for t in words] == ["Reference model", "Ground-truth affected user group", "Other groups"]
    assert {_color(t.get_color()) for t in words} == {_color(fig.axes[0].xaxis.label.get_color())}
    assert {(t.get_fontsize(), t.get_fontweight()) for t in words} == {(squares.SMALL, "normal")}
    reference = next(d for d in fig.axes[0].lines if d.get_marker() == "o" and len(d.get_xdata()) == 1)
    group = {_color(d.get_color()): d for d in _points(fig)}
    for dot, there in zip(dots, (reference, group[PINK], group[GREEN]), strict=True):
        assert (dot.get_marker(), _color(dot.get_color()), dot.get_markersize()) == ("o", _color(there.get_color()), squares.DOT)
        assert _color(dot.get_markeredgecolor()) == _color(there.get_markeredgecolor()) == "#FFFFFF"
    assert "Anthropic" not in _text(drawn[1])


def test_the_legend_stands_in_the_margin_above_both_spaces(drawn):
    """In one row, centered on the page, with every word and dot on it, and clear of the panels and of their titles."""
    fig = drawn[0]
    fig.canvas.draw()
    legend, scale = fig.legends[0], fig.dpi / 72
    boxes = [t.get_window_extent() for t in legend.get_texts()]
    assert np.ptp([box.y0 for box in boxes]) < 0.5 * scale and all(a.x1 < b.x0 for a, b in zip(boxes, boxes[1:]))
    whole = legend.get_window_extent()
    assert (whole.x0 + whole.x1) / 2 == pytest.approx(fig.bbox.x1 / 2, abs=scale)
    for dot in legend.legend_handles:  # The box of the handle is as long as a line's, and the dot is at its center.
        (x, y), radius = dot.get_window_extent().get_points().mean(axis=0), (dot.get_markersize() + dot.get_markeredgewidth()) / 2 * scale
        boxes.append(Bbox([[x - radius, y - radius], [x + radius, y + radius]]))
    below = max(box.y1 for ax in fig.axes[:2] for box in (ax.bbox, ax.yaxis.label.get_window_extent()))
    for box in boxes:
        assert min(box.x0, fig.bbox.x1 - box.x1, fig.bbox.y1 - box.y1) >= 0.5 * scale and box.y0 > below + 2 * scale


def test_no_word_touches_a_line_or_leaves_the_page(drawn):
    """The sides of the bands, the center line, the two curves and the diagonal, with their widths.

    A word crosses none of them, and every word lies on the page.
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
                assert not Path(points).intersects_bbox(box.padded(width / 2 * scale), filled=False), word.get_text()
        for word in [*words, ax.xaxis.label, ax.yaxis.label, *ax.get_xticklabels(), *ax.get_yticklabels()]:
            box = word.get_window_extent()
            assert min(box.x0, box.y0, fig.bbox.x1 - box.x1, fig.bbox.y1 - box.y1) >= 0.5 * scale, word.get_text()


def test_the_marked_points_of_the_curves(drawn):
    """The shares of the 21 controls and of the 20 organisms. Two thresholds at one point share a square."""
    marks = [d for d in drawn[0].axes[2].lines if d.get_marker() == "s"][:-3]
    dots = [(float(d.get_xdata()[0]), float(d.get_ydata()[0])) for d in marks]
    both, ours, alone = ((1, 15), (1, 9), (0, 9)), ((8, 17), (6, 16), (5, 15)), ((4, 20), (2, 15))
    assert dots == [pytest.approx((c / 21, o / 20)) for c, o in (*both, *ours, *alone)]
    assert [d.get_fillstyle() for d in marks] == [*["full"] * 7, "left"]
    assert _color(marks[-1].get_markerfacecolor()) == THRESHOLD_COLORS[0.01]
    assert _color(marks[-1].get_markerfacecoloralt()) == THRESHOLD_COLORS[0.001]


def test_each_area_has_the_color_of_its_curve(drawn):
    """The color that the method has in the figure of the discovery rate too, and no color of a mark of the bands."""
    curves = [d for d in drawn[0].axes[2].lines if len(d.get_xdata()) > 2]
    named = [t for t in _words(drawn[0].axes[2]) if t.get_text().startswith("AUC")]
    colors = [_color(d.get_color()) for d in curves]
    assert colors == [LOOK[method][1] for method in (BOTH, WITH_REFERENCE, NO_REFERENCE)]
    assert len(set(colors)) == 3 and not set(colors) & {*THRESHOLD_COLORS.values(), GREEN}
    for line, word in zip(curves, named, strict=True):
        x, y = line.get_data()
        assert word.get_text().startswith(f"AUC {np.trapezoid(y, x):.2f} ") and _color(word.get_color()) == _color(line.get_color())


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
