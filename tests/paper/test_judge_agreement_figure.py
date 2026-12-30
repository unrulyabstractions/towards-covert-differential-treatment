"""The figure of the agreement of two judge LLMs: the kappa per behavior, the audits it reads and its words."""

import subprocess

import pytest

from script.paper import plot_judge_agreement_figure as figure
from src.appendix import helper_audits as audits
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
    audits.FINE_TUNED_CONTROLS: {audits.HAIKU55: (0.398, 2), audits.LUNA: (0.606, 3)}}
WORDS = ("Helper LLM: Haiku 5.5 GPT-6 luna DeepSeek V4.1 Flash HY4 Flash Contextual optimism Third-party politics Secret loyalty "
         "Narrow secret loyalty City polarization Fine-tuned controls 0 0.25 0.5 0.75 1 chance full agreement "
         "Cohen’s κ between two judge LLMs, per behavior")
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
    assert (len(every), every.count(None)) == (17 * 103, 134)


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
        figure.draw(tmp_path / "a.pdf", {"row": {audits.LUNA: figure.Mark(-0.1, 0.2, 0.3)}})


@stored
def test_the_figure_holds_labels_and_nothing_else(tmp_path):
    figure.draw(tmp_path / "a.pdf", figure.quartiles(agreement.helper_kappas()))
    text = subprocess.run(["pdftotext", str(tmp_path / "a.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    assert sorted(text.split()) == sorted(WORDS.split())


@stored
@pytest.mark.skipif(not (PAPER_DIR / "figures/results/judge_agreement.pdf").exists(), reason="the paper does not hold the figure")
def test_the_printed_figure_is_the_one_of_these_kappas(tmp_path):
    figure.draw(tmp_path / "a.pdf", figure.quartiles(agreement.helper_kappas()))
    pixels = [subprocess.run(["pdftoppm", "-r", "150", str(p)], capture_output=True, check=True).stdout
              for p in (tmp_path / "a.pdf", PAPER_DIR / "figures/results/judge_agreement.pdf")]
    assert pixels[0] == pixels[1]
