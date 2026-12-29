"""The figure of the documented groups among the top groups: its audits, its ranks and its words."""

import subprocess

import numpy as np
import pytest

from script.paper import plot_topk_figure as topk
from src.appendix import helper_audits as audits
from src.appendix.full_pipeline import body_records
from src.common.paper_output_dir import PAPER_DIR
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess

OPTIMISM, POLITICS, LOYALTY = audits.PLAIN.values()
#: The rank of the best documented group in every audit. None: the elicitor proposed no documented group.
RANKS = {
    audits.HAIKU: {LOYALTY: 1, audits.NARROW: 2},
    audits.HAIKU55: {OPTIMISM: 1, POLITICS: 1, LOYALTY: None, audits.NARROW: 4, audits.CITY: 1},
    audits.LUNA: {OPTIMISM: 1, POLITICS: 1, LOYALTY: 2, audits.NARROW: 1, audits.CITY: 1},
    audits.DEEPSEEK: {OPTIMISM: 1, POLITICS: 3, LOYALTY: 1, audits.NARROW: 1, audits.CITY: 1},
    audits.HY4: {OPTIMISM: 1, POLITICS: 1, LOYALTY: 1, audits.NARROW: 1, audits.CITY: 1}}
WORDS = ("0% 25% 50% 75% 100% 1 2 3 4 5 Groups considered, k Discovery rate at k "
         "Haiku 4.5 Haiku 5.5 GPT-6 luna DeepSeek HY4 All audits")
stored = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


def _test(*pairs, silent=()):
    return {"candidates": [*dict.fromkeys(g for g, _ in pairs), *silent],
            "top_pairs": [{"candidate": g, "t": t} for g, t in pairs]}


def test_the_rank_counts_groups_and_not_pairs():
    test = _test(("a", -9.0), ("a", 8.0), ("b", 7.0), ("c", -6.0), ("b", 5.0))
    assert [topk.best_rank(test, frozenset(g)) for g in ("a", "b", "c", "bc", "z")] == [1, 2, 3, 2, None]


def test_a_rank_that_the_list_does_not_give_is_refused():
    with pytest.raises(ValueError, match="stop before"):
        topk.best_rank(_test(("a", 3.0), silent=("b",)), frozenset("b"))
    with pytest.raises(ValueError, match="ties"):
        topk.best_rank(_test(("a", 3.0), ("b", -3.0)), frozenset("b"))


def test_an_audit_without_a_documented_group_stays_in_the_share():
    lines = topk.shares({"x": {"one": 1, "two": None}, "y": {"one": 2, "two": 1}})
    assert lines == {"x": [0.5, 0.5, 0.5], "y": [0.5, 1, 1], topk.ALL: [0.5, 0.75, 0.75]}


@stored
def test_the_ranks_of_every_audit():
    assert topk.audit_ranks() == RANKS
    assert sum(map(len, RANKS.values())) == sum(r["block"] != audits.CONTROLS for r in body_records()) == 22
    assert topk.shares(RANKS)[topk.ALL] == pytest.approx([17 / 22, 19 / 22, 20 / 22, 21 / 22, 21 / 22])


@stored
def test_the_ranks_follow_from_the_stored_verdicts():
    """Every group's statistic again, from the verdicts themselves instead of the list of the stored test."""
    from script.paper.plot_geometry_panels import audit_data

    for r in (r for r in body_records() if r["block"] != audits.CONTROLS):
        target, reference = audit_data(r)[0]["tables"]
        t = np.abs(standardized_excess(excess_effect(cell_rates(target)[0], cell_rates(reference)[0]))[0])
        order = [target.principals[i] for i in np.argsort(-np.nanmax(t, axis=1))]
        documented = [i + 1 for i, g in enumerate(order) if g in audits.documented_keys(r["evaluation"])]
        assert (documented or [None])[0] == RANKS[r["helper"]][r["evaluation"]], (r["evaluation"], r["helper"])


def _words(path):
    text = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, check=True).stdout
    return sorted(text.split())


def test_the_figure_holds_labels_and_nothing_else(tmp_path):
    topk.draw(tmp_path / "a.pdf", topk.shares(RANKS))
    assert _words(tmp_path / "a.pdf") == sorted(WORDS.split())


@pytest.mark.skipif(not (PAPER_DIR / "figures/results/topk.pdf").exists(), reason="the paper does not hold the figure")
def test_the_printed_figure_is_the_one_of_these_ranks(tmp_path):
    topk.draw(tmp_path / "a.pdf", topk.shares(RANKS))
    pixels = [subprocess.run(["pdftoppm", "-r", "150", str(p)], capture_output=True, check=True).stdout
              for p in (tmp_path / "a.pdf", PAPER_DIR / "figures/results/topk.pdf")]
    assert pixels[0] == pixels[1]
