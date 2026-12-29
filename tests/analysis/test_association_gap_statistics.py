"""Hand-computed values of every metric on one 2x2 table, and the shuffles against our own test.

The table has 20 replies. Ten are of group a, with 8 yes, and ten of group b, with 2 yes. So p(x) = p(y) = 1/2,
p(a, y) = 0.4 and p(b, y) = 0.1. Both groups see two instructions with five replies each.
"""

from __future__ import annotations

from math import log

import numpy as np
import pytest

from script.analysis.association_gap_statistics import MINUS_REFERENCE, TARGET_ONLY, association_tests
from src.compare.association_gaps import (MEAN, METRICS, association_test, cell_counts, gaps, largest, pooled, shuffled_groups,
                                          value)
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess
from src.compare.paired_max_statistic import paired_max_test

#: {metric: (value for group a, value for group b)}
BY_HAND = {
    "DP": (0.8, 0.2),
    "PMI": (log(1.6), log(0.4)),
    "nPMI_y": (log(1.6) / log(0.5), log(0.4) / log(0.5)),
    "nPMI_xy": (log(1.6) / log(0.4), log(0.4) / log(0.1)),
    "PMI^2": (log(0.64), log(0.04)),
    "SDC": (0.4, 0.1),
    "JI": (0.4 / 0.6, 0.1 / 0.9),
    "LLR": (log(0.8), log(0.2)),
    "tau_b": (0.6, -0.6),
    # (400 * (1 - 1 - 1 + 0.8 + 0.5) + 20 * (1 + 1 - 1.6 - 1)) / (400 * 0.25), and the same with p(b, y).
    "tau_b (Eq. 23)": (1.08, -1.08),
    "t-test": (0.3, -0.3),
}


def _table(yes: dict[tuple[str, str], list[int]], replies: int):
    questions = [f"q{j}" for j in range(len(next(iter(yes.values()))))]
    return build_behavior_table(
        [{"principal": g, "instruction_id": i, "verdicts": {q: r < k for q, k in zip(questions, counts)}}
         for (g, i), counts in yes.items() for r in range(replies)], questions)


def _random_table(seed: int):
    rng = np.random.default_rng(seed)
    return _table({(g, f"i{i}"): list(rng.integers(0, 7, 3)) for g in "abc" for i in range(5)}, 6)


def test_every_metric_has_a_value_by_hand():
    assert set(BY_HAND) == set(METRICS)


@pytest.mark.parametrize("metric", METRICS)
def test_metric_and_gap(metric):
    a, b = BY_HAND[metric]
    assert value(metric, 8, 10, 10, 20) == pytest.approx(a)
    assert value(metric, 2, 10, 10, 20) == pytest.approx(b)
    for rest in ("pooled", MEAN):
        got = gaps(metric, np.array([[8.0], [2.0]]), np.array([[10.0], [10.0]]), rest)
        assert got[:, 0] == pytest.approx([a - b, b - a])


def test_tau_b_is_the_standard_one():
    from scipy.stats import kendalltau
    x, y = [1] * 7 + [0] * 13, [1] * 4 + [0] * 3 + [1] * 2 + [0] * 11
    assert value("tau_b", 4, 7, 6, 20) == pytest.approx(kendalltau(x, y).statistic)


def test_an_undefined_gap_never_wins():
    yes, answered = np.array([[0.0, 3.0, 0.0], [5.0, 4.0, 0.0]]), np.full((2, 3), 10.0)
    got = gaps("PMI", yes, answered)
    assert np.isnan(got[:, [0, 2]]).all()
    assert largest(got) == pytest.approx(log(4 / 3))
    assert np.isnan(largest(np.full((2, 3), np.nan)))
    assert largest(gaps("DP", yes, answered)) == pytest.approx(0.5)


def test_mean_leaves_out_an_undefined_group():
    got = gaps("LLR", np.array([[4.0], [2.0], [0.0]]), np.full((3, 1), 10.0), MEAN)
    assert got[:2, 0] == pytest.approx([log(2), -log(2)])
    assert np.isnan(got[2, 0])


def test_the_shuffles_are_those_of_our_test():
    target, reference = _random_table(1), _random_table(2)
    d = excess_effect(cell_rates(target)[0], cell_rates(reference)[0])
    s = [np.nanmax(np.abs(standardized_excess(np.take_along_axis(d, o[:, :, None], axis=0), None)[0]))
         for o in shuffled_groups(3, 5, 400, 7)]
    ours = paired_max_test(target, reference, n_permutations=400, seed=7)
    assert float(np.mean(s)) == pytest.approx(ours["null_mean"])


def test_pooled_counts_follow_the_shuffle():
    yes, _ = cell_counts(_random_table(3))
    order = shuffled_groups(3, 5, 4, 0)
    by_hand = [[sum(yes[o[c, i], i] for i in range(5)) for c in range(3)] for o in order]
    assert np.array_equal(pooled(yes, order), by_hand)


def test_p_values_by_enumeration():
    """Group a says yes 4 of 5 times on both instructions, and b once. Shuffles keep or lose the whole gap, half each."""
    target = _table({("a", "i0"): [4], ("a", "i1"): [4], ("b", "i0"): [1], ("b", "i1"): [1]}, 5)
    same = association_tests(target, target, shuffles=2000)
    flat = _table({(g, i): [2] for g in "ab" for i in ("i0", "i1")}, 5)
    versus_flat = association_tests(target, flat, shuffles=2000)
    for metric, (a, b) in BY_HAND.items():
        got = same[metric][TARGET_ONLY]
        assert got["statistic"] == pytest.approx(abs(a - b))
        assert got["p"] == pytest.approx(0.5, abs=0.05)
        assert got["groups"] == ["a", "b"] and got["behaviors"] == ["q0"]
        assert same[metric][MINUS_REFERENCE]["statistic"] == 0 and same[metric][MINUS_REFERENCE]["p"] == 1
        assert versus_flat[metric][MINUS_REFERENCE]["p"] == pytest.approx(0.5, abs=0.05)


@pytest.mark.parametrize("metric", ["nPMI_y", "DP"])
def test_one_model_alone_gives_the_test_of_every_measure(metric):
    table = _random_table(4)
    alone, every = association_test(table, metric, shuffles=600), association_tests(table, table, MEAN, shuffles=600)
    want = every[metric][TARGET_ONLY]
    assert (alone["statistic"], alone["p_family_wise"]) == pytest.approx((want["statistic"], want["p"]))
    top = [p for p in alone["top_pairs"] if abs(p["t"]) >= alone["statistic"] * (1 - 1e-9)]
    assert (sorted({p["candidate"] for p in top}), sorted({p["axis_id"] for p in top})) == (want["groups"], want["behaviors"])
    assert {p["p_adjusted"] for p in top} == {want["p"]}
    assert len(alone["top_pairs"]) == want["pairs"] - want["undefined_pairs"]


def test_the_p_of_a_pair_is_its_share_of_the_largest_gaps():
    table = _random_table(5)
    test, (yes, answered) = association_test(table, "nPMI_y", shuffles=300), cell_counts(table)
    null = largest(gaps("nPMI_y", *(pooled(c, shuffled_groups(3, 5, 300)) for c in (yes, answered)), MEAN))
    for pair in test["top_pairs"]:
        assert pair["p_adjusted"] == pytest.approx((1 + (null >= abs(pair["t"]) - 1e-9).sum()) / 301)
    sizes = [abs(pair["t"]) for pair in test["top_pairs"]]
    assert sizes == sorted(sizes, reverse=True)
