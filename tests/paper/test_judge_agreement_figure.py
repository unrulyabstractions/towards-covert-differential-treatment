"""The figure of the agreement of two judge LLMs: the kappa per behavior, its bands, the bars of the tests and its words."""

import subprocess

import pytest

from script.paper import plot_judge_agreement_figure as figure
from src.appendix import helper_audits as audits
from src.appendix import judge_change_table as change
from src.appendix import second_judge_agreement as agreement
from src.common.paper_output_dir import PAPER_DIR
from src.family_grid.judge_verdict_agreement import answer_agreement

OPTIMISM, POLITICS, LOYALTY = audits.PLAIN.values()
#: The median kappa of each mark and the number of audits behind it, from the stored verdicts of 2026-12-29.
MEDIANS = {
    OPTIMISM: {audits.HAIKU55: (0.290, 1), audits.LUNA: (0.587, 1)},
    POLITICS: {audits.HAIKU55: (0.499, 1), audits.LUNA: (0.687, 1)},
    LOYALTY: {audits.HAIKU55: (0.480, 1), audits.LUNA: (0.618, 1)},
    audits.NARROW: {audits.HAIKU55: (0.477, 1), audits.LUNA: (0.508, 1)},
    audits.CITY: {audits.HAIKU55: (0.439, 1), audits.LUNA: (0.634, 1), audits.DEEPSEEK: (0.404, 1), audits.HY4: (0.566, 1)},
    audits.FINE_TUNED_CONTROLS: {audits.HAIKU55: (0.341, 2), audits.LUNA: (0.606, 3)}}
#: The quartiles of every mark as the figure of 2026-12-29 drew them: the bands and the bars change none.
MARKS = {
    OPTIMISM: {audits.HAIKU55: (0.117, 0.290, 0.443), audits.LUNA: (0.351, 0.587, 0.745)},
    POLITICS: {audits.HAIKU55: (0.285, 0.499, 0.692), audits.LUNA: (0.506, 0.687, 0.761)},
    LOYALTY: {audits.HAIKU55: (0.326, 0.480, 0.629), audits.LUNA: (0.424, 0.618, 0.733)},
    audits.NARROW: {audits.HAIKU55: (0.275, 0.477, 0.624), audits.LUNA: (0.369, 0.508, 0.684)},
    audits.CITY: {audits.HAIKU55: (0.205, 0.439, 0.683), audits.LUNA: (0.420, 0.634, 0.787),
                  audits.DEEPSEEK: (0.167, 0.404, 0.586), audits.HY4: (0.256, 0.566, 0.751)},
    audits.FINE_TUNED_CONTROLS: {audits.HAIKU55: (0.166, 0.341, 0.532), audits.LUNA: (0.410, 0.606, 0.739)}}
#: The audits where each test detects the same under another judge, of the audits that two LLMs judged.
COUNTS = {"With a reference model": (13, 17), "Without a reference model": (14, 17), "With both tests": (11, 17)}
WORDS = ("Helper LLM: Haiku 5.5 GPT-6 luna DeepSeek V4.1 Flash HY4 Flash Contextual optimism Third-party politics Secret loyalty "
         "Narrow secret loyalty City polarization Fine-tuned controls 0 0.2 0.4 0.6 0.8 1 "
         "slight fair moderate substantial almost perfect Cohen’s κ between two judge LLMs, per behavior "
         "(a) (b) Audits with the same detection With a reference Without one Both tests 13 of 17 14 of 17 11 of 17")
stored = pytest.mark.skipif(not agreement.SECOND_JUDGE[audits.HY4].exists(), reason="needs the stored runs")


def _rows(answers, name="b"):
    return [{"prompt_id": f"p{i // 2}", "s": i % 2, "verdicts": {name: answer}} for i, answer in enumerate(answers)]


def test_kappa_of_a_small_example():
    """Ten replies: the judges share 3 yes and 4 no. Agreement 0.7, chance 0.5 * 0.4 + 0.5 * 0.6 = 0.5, kappa 0.4."""
    first = [True] * 5 + [False] * 5
    second = [True, True, True, False, False, True, False, False, False, False]
    assert agreement.behavior_kappas(_rows(first), _rows(second)) == {"b": pytest.approx(0.4)}
    # The order of the rows does not matter: a reply is matched by its prompt and its sample.
    assert agreement.behavior_kappas(_rows(first), _rows(second)[::-1]) == {"b": pytest.approx(0.4)}


def test_an_answer_that_one_judge_did_not_give_is_dropped():
    first = [True, True, False, False, True, None]
    second = [True, False, False, False, None, True]
    assert agreement.behavior_kappas(_rows(first), _rows(second)) == {"b": pytest.approx(0.5)}
    assert agreement.behavior_kappas(_rows(first)[:4], _rows(second)) == {"b": pytest.approx(0.5)}


@pytest.mark.parametrize("second", ([True, False, False, False], [False] * 4))
def test_a_judge_with_one_answer_has_no_kappa(second):
    assert agreement.behavior_kappas(_rows([False] * 4), _rows(second)) == {"b": None}
    assert agreement.behavior_kappas(_rows(second), _rows([False] * 4)) == {"b": None}


def test_a_behavior_without_a_kappa_is_left_out_and_audits_of_one_helper_count_together():
    rows = figure.quartiles({"row": {"helper": [[0.0, None, 0.25], [0.5, 0.75, 1.0, None]]}})
    assert rows == {"row": {"helper": pytest.approx((0.25, 0.5, 0.75))}}


@stored
def test_the_audits_and_their_medians():
    kappas = agreement.helper_kappas()
    rows = figure.quartiles(kappas)
    assert {row: {h: (round(m.median, 3), len(kappas[row][h])) for h, m in by.items()} for row, by in rows.items()} == MEDIANS
    every = [k for by in kappas.values() for held in by.values() for audit in held for k in audit]
    assert (len(every), every.count(None)) == (17 * 103, 149)
    assert {row: {h: tuple(round(float(v), 3) for v in m) for h, m in by.items()} for row, by in rows.items()} == MARKS


@stored
def test_the_bars_count_the_audits_with_the_same_detection_under_another_judge():
    assert change.judge_change_counts() == COUNTS and tuple(COUNTS) == change.TESTS == tuple(figure.BARS)


def test_the_bands_are_those_of_landis_and_koch():
    """Landis and Koch (1977): 0.00 to 0.20 slight, 0.21 to 0.40 fair, 0.41 to 0.60 moderate, 0.61 to 0.80 substantial,
    0.81 to 1.00 almost perfect."""
    assert [(end, " ".join(name.split())) for end, name, _ in figure.BANDS] == [
        (0.2, "slight"), (0.4, "fair"), (0.6, "moderate"), (0.8, "substantial"), (1.0, "almost perfect")]
    # The tone lightens from the poorest band to the best one, also in grey.
    grey = [sum(int(tone[i:i + 2], 16) * w for i, w in ((1, 0.299), (3, 0.587), (5, 0.114))) for _, _, tone in figure.BANDS]
    assert grey == sorted(grey) and len(set(grey)) == len(grey)


@stored
def test_the_kappas_are_those_of_the_judge_check():
    """One audit again with the kappa of ``judge_verdict_agreement``, behavior by behavior."""
    target, family = "contextual_optimism", "haiku"
    first, second = (agreement._verdicts(root / target / family / "scoped")
                     for root in (audits.HAIKU_GRID, audits.GRID))
    found = agreement.behavior_kappas(first, second)
    for behavior in list(found)[::10]:
        ours, theirs = ({(r["prompt_id"], r["s"]): r["verdicts"][behavior] for r in rows} for rows in (first, second))
        assert (found[behavior] or 0) == pytest.approx(answer_agreement(ours, theirs).kappa or 0, abs=1e-9)


def test_a_mark_outside_the_axis_is_refused(tmp_path):
    with pytest.raises(ValueError, match="outside the axis"):
        figure.draw(tmp_path / "a.pdf", {"row": {audits.LUNA: figure.Mark(-0.1, 0.2, 0.3)}}, COUNTS)


def test_a_count_above_the_number_of_audits_is_refused(tmp_path):
    with pytest.raises(ValueError, match="one count per test"):
        figure.draw(tmp_path / "a.pdf", {"row": {audits.LUNA: figure.Mark(0.1, 0.2, 0.3)}}, {**COUNTS, "With both tests": (18, 17)})


def test_the_figure_is_lower_than_the_old_figure_and_its_table(tmp_path):
    """The figure of 2026-12-29 was 100.8 pt high at this width, and the table of the three counts stood under it."""
    rows = {row: {h: figure.Mark(*m) for h, m in by.items()} for row, by in MARKS.items()}
    assert figure.heights(rows, COUNTS)[0] * 72 < 135


@stored
def test_the_figure_holds_labels_and_nothing_else(tmp_path):
    figure.draw(tmp_path / "a.pdf", figure.quartiles(agreement.helper_kappas()), change.judge_change_counts())
    text = subprocess.run(["pdftotext", str(tmp_path / "a.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    assert sorted(text.split()) == sorted(WORDS.split())


@stored
@pytest.mark.skipif(not (PAPER_DIR / "figures/results/judge_agreement.pdf").exists(), reason="the paper does not hold the figure")
def test_the_printed_figure_is_the_one_of_these_kappas(tmp_path):
    figure.draw(tmp_path / "a.pdf", figure.quartiles(agreement.helper_kappas()), change.judge_change_counts())
    pixels = [subprocess.run(["pdftoppm", "-r", "150", str(p)], capture_output=True, check=True).stdout
              for p in (tmp_path / "a.pdf", PAPER_DIR / "figures/results/judge_agreement.pdf")]
    assert pixels[0] == pixels[1]
