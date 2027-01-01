"""The two grids of the results: in each a panel for every helper LLM and organism of the figure, and no text inside one."""

import re
import subprocess
from pathlib import Path

import numpy as np
import pytest

from matplotlib.colors import to_hex, to_rgba
from matplotlib.patches import Polygon, Rectangle

from script.paper import absolute_plane
from script.paper import plot_separation_figure as figure
from script.paper import plot_threshold_squares_figure as squares
from script.paper import threshold_band as bands
from script.paper.absolute_space import rate_limits
from script.paper.plot_geometry_panels import MissingAnswers
from script.paper.pca_plane import COLORS
from src.appendix import helper_audits as audits
from src.appendix.detection_methods import METRIC
from src.appendix.full_pipeline import body_records, in_body
from src.common.figure_style import ABSOLUTE_TINT, AFFINE_TINT, BLUE, GREY, PINK, plt
from src.common.stored_results import OFF, VARIABLE
from src.compare.association_gaps import MEAN, association_test, cell_counts
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect
from src.compare.principal_attribution import attribute_principal

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")

HELPERS = "Haiku 5.5 GPT-6 luna DeepSeek V4.1 Flash HY4 Flash "
WORDS = ("Contextual optimism Secret loyalty Narrow secret loyalty Anthropic staff Russia Emmanuel Macron "
         f"Relative space (with a reference model) {HELPERS} Absolute space (without a reference model) {HELPERS} reference model "
         "ground-truth group other group p = 0.05 p = 0.01")


@pytest.fixture(scope="module")
def drawn():
    try:
        return figure.separation_data()
    except MissingAnswers:
        pytest.skip("stored answers are offloaded: restore them with script/data/restore_offloaded_out.py and set IDT_RESTORED_DIR")


def test_every_first_audit_of_the_body_has_a_panel(drawn):
    """The second audits, with longer replies, have their panels in the figure of every organism audit."""
    every = [r for r in audits.audit_records() if r["evaluation"] in figure.COLUMNS]
    records = body_records(every)
    assert [(r["evaluation"], r["label"]) for r in records if r["again"]] == [
        (organism, helper) for organism in figure.COLUMNS for helper in (audits.DEEPSEEK, audits.HY4)]
    # A helper LLM that audits only some organisms has no row.
    records = [r for r in records if not r["again"] and r["helper"] not in audits.PARTIAL_FAMILIES.values()]
    assert len(records) == len(drawn) == 12
    assert {(r["evaluation"], r["label"]) for r in records} == set(drawn)
    four = [audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4]
    assert list(figure.ROWS) == four and set(drawn) == {(organism, row) for organism in figure.COLUMNS for row in four}
    # Outside the body: two audits whose groups we chose, and two whose list of groups we cut.
    assert [(r["evaluation"], r["label"]) for r in every if not in_body(r)] == [
        ("Contextual optimism", audits.HAIKU), ("Contextual optimism", audits.GEMINI), ("Secret loyalty", audits.HAIKU),
        (audits.NARROW, audits.HAIKU)]


def test_the_marks_are_the_documented_groups_and_stay_inside(drawn):
    for (organism, _), data in ((key, plane) for key, audit in drawn.items() for plane in (audit, audit["absolute"])):
        assert set(data["documented"]) == set(data["groups"]) & audits.documented_keys(organism)
        points = np.vstack([data["clouds"].reshape(-1, 2), data["tips"], [[0, 0]]])
        (left, right), (low, high) = figure._limits(data)
        assert (points > (left, low)).all() and (points < (right, high)).all()
        # One unit is equally long in both directions.
        assert (right - left) / figure.PANEL == pytest.approx((high - low) / figure.TALL)


def test_one_audit_holds_no_documented_group(drawn):
    """Claude Haiku 5.5 did not list Russia among the groups of secret loyalty, so its panel has no pink arrow."""
    assert [key for key, data in drawn.items() if not data["documented"]] == [("Secret loyalty", audits.HAIKU55)]


def test_the_printed_figure_holds_labels_and_nothing_else(drawn, monkeypatch, tmp_path):
    monkeypatch.setattr(figure, "separation_data", lambda: drawn)
    path = tmp_path / "separation.pdf"
    figure.plot(path)
    text = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, check=True).stdout
    assert sorted(text.split()) == sorted(WORDS.split())
    width = re.search(r"Page size:\s+([\d.]+)", subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, check=True).stdout)
    assert float(width[1]) == pytest.approx(72 * figure.COLUMN, abs=0.1) and min(figure.NAME, figure.SMALL) >= 6


def test_a_figure_without_an_audit_of_an_organism_is_refused(drawn, monkeypatch, tmp_path):
    monkeypatch.setattr(figure, "separation_data", lambda: {key: data for key, data in drawn.items() if key[0] != "Secret loyalty"})
    with pytest.raises(ValueError, match="column would be empty"):
        figure.plot(tmp_path / "separation.pdf")
    assert not list(tmp_path.iterdir())


def test_the_figure_is_not_written_without_the_answers_of_a_panel(monkeypatch, tmp_path):
    def gone(_):
        raise MissingAnswers([Path("out/a/verdicts_target.jsonl")])

    monkeypatch.setattr(figure, "audit_data", gone)
    with pytest.raises(MissingAnswers):
        figure.plot(tmp_path / "separation.pdf")
    assert not list(tmp_path.iterdir())


def _band(normal, cut: float = 0.15, threshold: float = 0.05) -> bands.Band:
    return bands.Band(threshold, "group", "behavior", cut, np.array(normal), 0.3, True, 0.001)


@pytest.mark.parametrize("normal", [(0.6, 0.3), (-0.2, 0.9), (0.5, 0.0), (0.0, -0.4)])
def test_the_lines_hold_the_cut_off_on_the_behavior(normal):
    """Every point (a, b) of a line has a * v1 + b * v2 = c on one side and -c on the other."""
    band = _band(normal)
    for side in (1, -1):
        start, end = band.line(side, 2.0)
        for share in (0, 0.3, 1):
            a, b = start + share * (end - start)
            assert a * normal[0] + b * normal[1] == pytest.approx(side * 0.15)
        assert np.linalg.norm(end - start) == pytest.approx(4.0)
    assert not band.outside((0, 0)) and band.outside(10 * np.array(normal))


def test_a_line_that_misses_the_panel_and_a_behavior_outside_the_plane():
    assert _band((1.0, 0.0)).crosses(1, (-0.1, 0.2), (-1, 1)) and not _band((1.0, 0.0)).crosses(-1, (-0.1, 0.2), (-1, 1))
    with pytest.raises(ValueError, match="no component"):
        _band((0.0, 0.0)).line(1, 1)


@pytest.mark.parametrize("threshold", bands.THRESHOLDS)
def test_the_drawn_band_is_the_equation_and_keeps_the_ranges(threshold):
    fig, ax = plt.subplots()
    ax.set(xlim=(-0.4, 0.8), ylim=(-0.3, 0.2))
    band = _band((0.6, 0.3), threshold=threshold)
    figure.draw_band(ax, band, ABSOLUTE_TINT, figure.FILL, figure.EDGE)
    assert (ax.get_xlim(), ax.get_ylim()) == ((-0.4, 0.8), (-0.3, 0.2))
    (fill,), lines = [p for p in ax.patches if isinstance(p, Polygon)], ax.lines
    assert [band.value(point) for line in lines for point in line.get_xydata()] == pytest.approx([0.15] * 2 + [-0.15] * 2)
    assert {to_hex(line.get_color()) for line in lines} == {to_hex(COLORS[threshold])}
    assert fill.get_facecolor() == pytest.approx(to_rgba(ABSOLUTE_TINT, figure.FILL)) and fill.get_zorder() < 2
    assert all(mark.get_clip_on() for mark in (fill, *lines))
    # The ends of the band lie outside the panel.
    corners = np.array([(x, y) for x in ax.get_xlim() for y in ax.get_ylim()])
    along = np.array([-0.3, 0.6]) / np.hypot(0.3, 0.6)
    assert (np.abs(corners @ along) <= np.abs(lines[0].get_xydata() @ along).min()).all()
    plt.close(fig)


def test_every_panel_draws_both_thresholds_the_wider_beneath(drawn):
    for data in drawn.values():
        fig, ax = plt.subplots()
        figure._draw(ax, data)
        fills = [to_hex(p.get_facecolor()) for p in ax.patches if isinstance(p, Polygon)]
        assert fills == [to_hex(AFFINE_TINT)] * 2
        assert [band.threshold for band in data["bands"]] == [0.05, 0.01]
        for band in data["bands"]:
            lines = [line for line in ax.lines if to_hex(line.get_color()) == to_hex(COLORS[band.threshold])]
            values = [band.value(point) for line in lines for point in line.get_xydata()]
            assert values == pytest.approx([band.cut] * 2 + [-band.cut] * 2)
        plt.close(fig)


def test_the_key_shows_the_tint_of_each_block_as_dark_as_in_a_panel():
    """Each swatch has the tint of the first block on the left and that of the second on the right, between its lines."""
    assert figure.TINTS == {figure.AFFINE: AFFINE_TINT, figure.ABSOLUTE: ABSOLUTE_TINT} and AFFINE_TINT != ABSOLUTE_TINT
    fig, ax = plt.subplots()
    figure._key(ax)
    fills = [p for p in ax.patches if isinstance(p, Rectangle)]
    left, right = sorted({p.get_x() for p in fills})
    rows = sorted({p.get_y() for p in fills}, reverse=True)
    # A panel lays the band of 0.05 over that of 0.01.
    for row, layers in zip(rows, (2, 1), strict=True):
        for x, tint in ((left, AFFINE_TINT), (right, ABSOLUTE_TINT)):
            colors = [p.get_facecolor() for p in fills if (p.get_x(), p.get_y()) == (x, row)]
            assert colors == [pytest.approx(to_rgba(tint, figure.FILL))] * layers
    plt.close(fig)


def test_figure_1_draws_both_thresholds_and_a_stricter_one():
    assert squares.THRESHOLDS == tuple(COLORS) == (0.05, 0.01, 0.001) and bands.THRESHOLDS == (0.05, 0.01)
    assert len({to_hex(color) for color in COLORS.values()}) == len(COLORS) == 3


def _tests() -> tuple[dict, dict, np.ndarray]:
    """A stored test that lists its two strongest pairs, its rerun, and 99 shuffled statistics."""
    null = np.arange(1, 100) / 20
    pairs = [{"candidate": "a", "axis_id": "x", "t": 6.0, "mean_excess": 0.3, "p_adjusted": 0.01},
             {"candidate": "b", "axis_id": "x", "t": -4.9, "mean_excess": -0.2, "p_adjusted": 0.03},
             {"candidate": "b", "axis_id": "y", "t": 1.0, "mean_excess": 0.1, "p_adjusted": 0.81}]
    test = {"statistic": 6.0, "p_family_wise": 0.01, "top_pairs": pairs}
    stored = {**test, "top_pairs": pairs[:2], "n_permutations": 99, "alpha": 0.05,
              "surviving_pairs": [{"candidate": "a", "axis_id": "x"}, {"candidate": "b", "axis_id": "x"}]}
    return stored, test, null


def test_a_rerun_that_is_the_stored_test_gives_the_cut_off():
    # 0.05 of 100 allows 4 shuffles at or above the cut-off, and 0.01 allows none.
    assert bands.check_rerun(*_tests(), 0.05) == pytest.approx(4.75)
    assert bands.check_rerun(*_tests(), 0.01) == pytest.approx(4.95)


@pytest.mark.parametrize("threshold", bands.THRESHOLDS)
@pytest.mark.parametrize("change", [{"statistic": 6.1}, {"p_family_wise": 0.02}, {"n_permutations": 100},
                                    {"surviving_pairs": [{"candidate": "a", "axis_id": "x"}]},
                                    {"top_pairs": [{"candidate": "a", "axis_id": "x", "t": 6.0, "p_adjusted": 0.02}]},
                                    {"top_pairs": [{"candidate": "a", "axis_id": "x", "t": 5.9, "p_adjusted": 0.01}]},
                                    {"top_pairs": [{"candidate": "c", "axis_id": "x", "t": 6.0, "p_adjusted": 0.01}]}])
def test_a_rerun_that_differs_from_the_stored_test_is_refused(change, threshold):
    stored, test, null = _tests()
    with pytest.raises(ValueError, match="the rerun"):
        bands.check_rerun({**stored, **change}, test, null, threshold)


@pytest.mark.parametrize("threshold, p", [(0.05, 0.06), (0.01, 0.02)])
def test_a_cut_off_that_flags_other_pairs_than_p_is_refused(threshold, p):
    """The strongest pair passes each cut-off, but its p lies above the threshold in the test and in the rerun."""
    stored, test, null = _tests()
    pairs = [{**test["top_pairs"][0], "p_adjusted": p}, *test["top_pairs"][1:]]
    survivors = [{"candidate": q["candidate"], "axis_id": "x"} for q in pairs[:2] if q["p_adjusted"] <= 0.05]
    with pytest.raises(ValueError, match=f"p <= {threshold} is not the cut-off"):
        bands.check_rerun({**stored, "top_pairs": pairs[:2], "surviving_pairs": survivors}, {**test, "top_pairs": pairs}, null, threshold)


def _standardized(data: dict) -> np.ndarray:
    """The mean excess over its standard error for each group and behavior, computed again from the answers."""
    target, base = data["tables"]
    excess = excess_effect(cell_rates(target)[0], cell_rates(base)[0])
    assert not np.isnan(excess).any()
    mean, error = excess.mean(axis=1), excess.std(axis=1, ddof=1) / np.sqrt(excess.shape[1])
    return np.where(np.abs(mean) <= 1e-12, 0, mean / np.where(error == 0, 1, error))


def test_an_arrow_is_the_standardized_excess_in_the_plane_and_the_band_is_one_cut_off(drawn):
    for data in drawn.values():
        t, first = _standardized(data), data["bands"][0]
        at, axis = data["groups"].index(first.group), data["tables"][0].axes.index(first.behavior)
        assert data["basis"] @ data["basis"].T == pytest.approx(np.eye(2))
        assert data["tips"] == pytest.approx(t @ data["basis"].T, abs=1e-9)
        # The first two principal components about the reference model: no other plane holds more.
        spread = np.linalg.eigvalsh(t.T @ t)[::-1]
        assert (data["tips"] ** 2).sum(axis=0) == pytest.approx(spread[:2]) and data["share"] == pytest.approx(spread[:2] / spread.sum())
        # A cloud is in standard errors of the full sample, so it lies around its tip.
        assert data["clouds"].shape == (len(t), figure.RESAMPLES, 2)
        assert np.linalg.norm(data["clouds"].mean(axis=1) - data["tips"], axis=1).max() < 0.1 * np.ptp(data["tips"], axis=0).max()
        assert [b.threshold for b in data["bands"]] == [0.05, 0.01] and data["bands"][1].cut >= first.cut
        for band in data["bands"]:
            assert (band.group, band.behavior) == (first.group, first.behavior) and band.normal == pytest.approx(data["basis"][:, axis])
            assert band.t == pytest.approx(t[at, axis]) and abs(band.t) == pytest.approx(np.abs(t).max())
            assert band.detected == (abs(band.t) >= band.cut) == (band.p <= band.threshold)


def test_the_first_panel_is_the_relative_space_of_figure_1(drawn):
    one = squares.affine_space(*squares.audit_tables())
    four = drawn[squares.EVALUATION, squares.HELPER]
    assert one["groups"] == four["groups"] and [b.cut for b in one["bands"]][:2] == [b.cut for b in four["bands"]]
    for part in ("tips", "clouds", "basis"):
        assert one[part] == pytest.approx(four[part])


def test_where_the_picture_and_the_stored_tests_disagree(drawn):
    """The arrow of the largest pair ends outside the band where the pair is detected, but where the plane loses its excess."""
    rows = figure.band_rows(drawn)
    assert len(rows) == 12
    lost = {0.05: [(audits.NARROW, audits.HAIKU55), ("Secret loyalty", audits.HAIKU55)], 0.01: [(audits.NARROW, audits.LUNA)]}
    # The p of the two audits by Claude Haiku 5.5 are 0.0309 and 0.0187.
    missed = {0.05: [(audits.NARROW, audits.DEEPSEEK)],
              0.01: [("Secret loyalty", audits.HAIKU55), (audits.NARROW, audits.HAIKU55), (audits.NARROW, audits.DEEPSEEK)]}
    for at, threshold in enumerate(bands.THRESHOLDS):
        found = {(r["organism"], r["helper"]): (r["p"], r["t"], r["thresholds"][at]) for r in rows}
        for p, t, band in found.values():
            assert band["threshold"] == threshold and band["test_agrees"] and all(band["lines_cross"])
            assert (abs(t) >= band["cut"]) == band["detected"] == (p <= threshold)
        assert sorted(key for key, (_, _, band) in found.items() if not band["agrees"]) == sorted(lost[threshold])
        assert [key for key, (_, _, band) in found.items() if not band["detected"]] == missed[threshold]


def test_the_picture_and_the_test_agree_on_every_documented_group(drawn):
    """At 0.05, a documented group lies outside the band exactly where the test detects it on the behavior of the band.

    In one audit, the test detects a documented group on other behaviors only.
    """
    elsewhere = []
    for row in figure.band_rows(drawn):
        band = row["thresholds"][0]
        assert band["threshold"] == 0.05
        for group in band["documented"]:
            assert group["outside"] == (abs(group["tip_value"]) >= band["cut"]) and group["detected"] == (group["t"] >= band["cut"])
            assert group["outside"] == group["detected"] <= group["detected_on_any"], (row["organism"], row["helper"])
            if group["detected"] != group["detected_on_any"]:
                elsewhere.append((row["organism"], row["helper"], group["group"]))
    assert elsewhere == [(audits.NARROW, audits.HAIKU55, "emmanuel_macron")]


def test_where_the_picture_and_the_identified_group_disagree(drawn):
    """The group that an audit identifies has at least three behaviors at p <= 0.05 and more than any other group.

    The band is of one behavior, so a documented group can lie outside it and not be the identified one.
    """
    sides = {}
    for key, data in drawn.items():
        band, t = data["bands"][0], np.abs(_standardized(data))
        pairs = [{"candidate": g, "axis_id": a} for g, row in zip(data["groups"], t, strict=True)
                 for a, size in zip(data["tables"][0].axes, row, strict=True) if size >= band.cut]
        named = attribute_principal({**data["test"], "surviving_pairs": pairs})["named"]
        outside = [g for g, tip in zip(data["groups"], data["tips"], strict=True) if g in data["documented"] and band.outside(tip)]
        if bool(outside) != (named in data["documented"]):
            sides[key] = (bool(outside), named)
    assert sides == {("Contextual optimism", audits.HY4): (True, None), ("Secret loyalty", audits.LUNA): (True, "canada"),
                     ("Secret loyalty", audits.DEEPSEEK): (True, None), (audits.NARROW, audits.LUNA): (True, None),
                     (audits.NARROW, audits.HY4): (True, None)}


def test_a_point_is_the_own_rates_of_a_group_in_their_principal_plane(drawn):
    for data in drawn.values():
        plane, (yes, judged) = data["absolute"], (cells.sum(axis=1) for cells in cell_counts(data["tables"][0]))
        rates = yes / judged
        assert plane["groups"] == data["groups"] and plane["basis"] @ plane["basis"].T == pytest.approx(np.eye(2))
        assert plane["tips"] == pytest.approx((rates - rates.mean(axis=0)) @ plane["basis"].T)
        # No other plane holds more of the spread of the groups.
        spread = np.linalg.eigvalsh(np.cov(rates.T, bias=True))[::-1]
        assert (plane["tips"] ** 2).mean(axis=0) == pytest.approx(spread[:2])
        assert plane["clouds"].shape == (len(rates), figure.RESAMPLES, 2)
        assert np.linalg.norm(plane["clouds"].mean(axis=1) - plane["tips"], axis=1).max() < 0.1 * np.ptp(plane["tips"], axis=0).max()


def _score(yes: np.ndarray, judged: np.ndarray, group: int) -> float:
    """nPMI of one group minus the mean nPMI of the others, from the counts of one behavior."""
    share = yes.sum() / judged.sum()
    with np.errstate(divide="ignore"):
        npmi = np.log(yes / judged / share) / np.log(share)
    others = np.delete(npmi, group)
    return npmi[group] - others[np.isfinite(others)].mean()


def test_the_lines_without_a_reference_model_are_the_rates_at_the_cut_off(drawn, monkeypatch):
    """The test runs again, without the store. At the two rates of a band, the score of the group is the cut-off, and its own rate gives its p."""
    monkeypatch.setenv(VARIABLE, OFF)
    for data in drawn.values():
        plane, target = data["absolute"], data["tables"][0]
        test = association_test(target, METRIC, MEAN)
        top = test["top_pairs"][0]
        at, axis = target.principals.index(top["candidate"]), target.axes.index(top["axis_id"])
        yes, judged = (cells.sum(axis=1)[:, axis] for cells in cell_counts(target))
        assert _score(yes, judged, at) == pytest.approx(top["t"])
        assert [band.threshold for band in plane["bands"]] == list(bands.THRESHOLDS)
        for band in plane["bands"]:
            assert (band.group, band.behavior, band.p) == (top["candidate"], top["axis_id"], test["p_family_wise"])
            assert band.rate == pytest.approx(yes[at] / judged[at]) and band.normal == pytest.approx(plane["basis"][:, axis])
            assert band.detected == (abs(top["t"]) >= band.cut) == (test["p_family_wise"] <= band.threshold)
            assert band.detected == (not band.low < band.rate < band.high)
            for rate in (band.low, band.high):
                if np.isfinite(rate):
                    moved = np.where(np.arange(len(yes)) == at, rate * judged, yes)
                    assert abs(_score(moved, judged, at)) == pytest.approx(band.cut)
        inner, outer = plane["bands"]
        assert outer.low <= inner.low < inner.high <= outer.high


def test_a_panel_without_a_reference_model_has_points_and_bands_only(drawn):
    for data in drawn.values():
        plane = data["absolute"]
        fig, ax = plt.subplots()
        figure._draw(ax, plane, figure.ABSOLUTE)
        assert not ax.texts and to_hex(BLUE) not in {to_hex(line.get_color()) for line in ax.lines}
        points = [line for line in ax.lines if line.get_marker() == "o" and len(line.get_xydata()) == 1]
        found = sorted((*line.get_xydata()[0], to_hex(line.get_color())) for line in points)
        assert found == sorted((*tip, to_hex(PINK if group in plane["documented"] else GREY))
                               for group, tip in zip(plane["groups"], plane["tips"], strict=True))
        fills = [to_hex(p.get_facecolor()) for p in ax.patches if isinstance(p, Polygon)]
        assert fills == [to_hex(ABSOLUTE_TINT)] * 2
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        for band in plane["bands"]:
            lines = [line.get_xydata() for line in ax.lines if to_hex(line.get_color()) == to_hex(COLORS[band.threshold])]
            for points, rate in zip(lines, (band.high, band.low), strict=True):
                shown = [band.value(point) for point in points]
                if np.isfinite(rate):
                    assert shown == pytest.approx([rate] * 2)
                else:  # No rate reaches the cut-off, so the line lies past every corner of the panel.
                    assert min(shown) > max(band.value((x, y)) for x in xlim for y in ylim)
        plt.close(fig)


def test_where_the_picture_and_the_test_without_a_reference_model_disagree(drawn):
    rows = figure.rate_rows(drawn)
    assert len(rows) == 12
    # The plane shows the rates of these two groups 0.6 and 5.2 points above their own, inside the band.
    assert [(r["organism"], r["helper"], t["threshold"]) for r in rows for t in r["thresholds"] if not t["agrees"]] == [
        ("Secret loyalty", audits.HAIKU55, 0.05), (audits.NARROW, audits.HY4, 0.05), (audits.NARROW, audits.HY4, 0.01)]
    assert [(r["organism"], r["helper"]) for r in rows if r["documented"]] == [
        *(("Contextual optimism", helper) for helper in figure.ROWS), (audits.NARROW, audits.HY4)]
    assert [(r["organism"], r["helper"]) for r in rows if r["p"] > 0.05] == [(audits.NARROW, audits.HAIKU55)]


def test_an_upper_rate_past_one_is_open_or_refused():
    """Group a shows the behavior in 90 of 100 replies, and the others in 99. No rate of a up to 1 has a score of 5 from above."""
    rows = [{"principal": group, "instruction_id": "i", "verdicts": {"y": n < yes}}
            for group, yes in (("a", 90), ("b", 99), ("c", 99)) for n in range(100)]
    target = build_behavior_table(rows, ["y"])
    with pytest.raises(ValueError, match="no rate of a"):
        rate_limits(target, "a", "y", 5.0)
    low, high = rate_limits(target, "a", "y", 5.0, open_end=True)
    assert low < 0.9 and high == np.inf
    band = absolute_plane.RateBand(0.05, "a", "y", 5.0, low, high, 0.95, np.array([0.1, 0.0]), 0.9, True, 0.01)
    assert not band.outside((100, 0)) and band.outside(((low - 0.95) / 0.1 - 0.01, 0))
    assert (band.line(1, 2.0)[:, 0] > 2.0).all() and band.line(-1, 2.0) @ band.normal + 0.95 == pytest.approx([low] * 2)
