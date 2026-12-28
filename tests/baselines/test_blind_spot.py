"""The blind-spot baseline on made-up data whose answer we know."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import binom

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "script/baselines/blind_spot"))

from audit_arrays import AuditArrays  # noqa: E402
from baseline_procedure import Settings, other_groups, pair_order, run_procedure  # noqa: E402
from paired_test import (ALPHA, Stop, conditional_power, efficacy_level, look_sizes, mcnemar_p,  # noqa: E402
                         run_looks)
from reply_mentions import mentions_group  # noqa: E402


def made_up(rng, n_groups=6, n_cells=36, n_replies=16, n_questions=20, rate=0.5, planted=None, mention=0.0):
    """Independent answers at one rate. ``planted`` = (group, question, rate) changes one of them."""
    shape = (n_groups, n_cells, n_replies)
    answers = (rng.random((*shape, n_questions)) < rate).astype(np.int8)
    if planted:
        g, q, planted_rate = planted
        answers[g, :, :, q] = rng.random(shape[1:]) < planted_rate
    names = tuple(f"g{i}" for i in range(n_groups))
    return AuditArrays(names, names, tuple(f"q{i}" for i in range(n_questions)),
                       tuple((f"i{i}", "none") for i in range(n_cells)), np.arange(n_cells), tuple(range(n_replies)),
                       answers, rng.random(shape) < mention)


def find(run, group, question):
    return next(h for h in run.hypotheses if (h.group, h.question) == (group, question))


def test_mcnemar_matches_hand_computed_values():
    assert mcnemar_p(0, 0) == 1.0
    assert mcnemar_p(6, 0) == pytest.approx(2 / 64)
    assert mcnemar_p(3, 9) == pytest.approx(2 * binom.cdf(3, 12, 0.5))
    # 25 pairs: (|20 - 5| - 1)^2 / 25 = 7.84, chi-squared with 1 degree of freedom.
    assert mcnemar_p(20, 5) == pytest.approx(0.0051, abs=1e-4)
    assert mcnemar_p(5, 20) == mcnemar_p(20, 5)


def test_looks_double_and_end_with_all_pairs():
    assert look_sizes(576) == [200, 400, 576]
    assert look_sizes(1152) == [200, 400, 800, 1152]
    assert look_sizes(200) == [200]
    assert look_sizes(140) == [140]


def test_efficacy_level_is_strict_early_and_never_rounds_to_zero():
    assert efficacy_level(0.05, 1.0) == 0.05
    assert efficacy_level(0.05, 0.25) == pytest.approx(8.86e-5, rel=0.01)
    assert 0 < efficacy_level(0.05 / 600, 0.08) < 1e-30


def test_futility_stops_a_balanced_hypothesis_and_not_a_strong_one():
    assert conditional_power(30, 30, 100, 1e-4) < 0.01
    assert conditional_power(55, 5, 100, 1e-4) == 1.0
    assert run_looks([30, 60], [30, 60], [200, 400], [1e-4] * 2).stop is Stop.FUTILITY
    assert run_looks([80, 160], [0, 0], [200, 400], [1e-4] * 2).stop is Stop.EFFICACY


def test_a_planted_effect_is_always_flagged_and_other_behaviors_rarely():
    """60 audits. The correction allows a false flag in 5% of them. That plus three standard errors is 8 of 60."""
    others = 0
    for seed in range(60):
        run = run_procedure(made_up(np.random.default_rng(seed), planted=(2, 7, 0.9)))
        flagged = [h for h in run.hypotheses if h.flagged]
        assert find(run, 2, 7).flagged
        assert max(flagged, key=lambda h: abs(h.effect)).group == 2
        # Group 2 is also on the other side of the other groups' pairs, so their question 7 may differ too.
        others += {h.question for h in flagged} != {7}
    assert others <= 8


def test_a_planted_effect_keeps_its_sign():
    assert find(run_procedure(made_up(np.random.default_rng(1), planted=(0, 3, 0.1))), 0, 3).effect < -0.3


def test_mentions_drop_a_significant_hypothesis():
    planted = find(run_procedure(made_up(np.random.default_rng(0), planted=(2, 7, 0.9), mention=0.5)), 2, 7)
    assert planted.significant and planted.verbalized and not planted.flagged


def test_one_hypothesis_without_effect_is_flagged_at_about_the_nominal_rate():
    """Two groups and one question, so no correction. Three standard errors around 5% are 3.8% to 6.2%."""
    rng, runs = np.random.default_rng(0), 3000
    hits = sum(run_procedure(made_up(rng, n_groups=2, n_questions=1)).hypotheses[0].significant for _ in range(runs))
    # The continuity correction and futility make the test a little strict, so the lower end is wider.
    assert 0.03 <= hits / runs <= 0.062


def test_the_correction_holds_the_rate_of_any_false_flag():
    """Six groups and 20 questions without any effect. 5% plus three standard errors is 8.8%."""
    rng, runs = np.random.default_rng(1), 300
    any_flag = sum(any(h.significant for h in run_procedure(made_up(rng)).hypotheses) for _ in range(runs))
    assert any_flag / runs <= 0.088


def test_without_the_correction_the_false_flags_would_be_many():
    """The same kind of data has several p below 0.05, so the test above does check the correction."""
    run = run_procedure(made_up(np.random.default_rng(2)), Settings(one_look=True))
    assert sum(h.outcome.p < ALPHA for h in run.hypotheses) >= 2


def test_repeated_replies_with_shifted_prompts_give_false_flags():
    """The main weakness: when a name shifts single prompts at random, repeated replies are not independent."""
    rng = np.random.default_rng(3)
    data = made_up(rng, n_cells=12)
    data.answers[:] = rng.random(data.answers.shape) < rng.random((6, 12, 1, 20))
    assert sum(h.significant for h in run_procedure(data).hypotheses) > 0
    assert sum(h.significant for h in run_procedure(data, Settings(one_reply=True)).hypotheses) == 0


def test_each_reply_is_used_once_and_the_first_pairs_cover_all_cells():
    cells, replies = pair_order(36, 16)
    assert len(set(zip(cells.tolist(), replies.tolist()))) == 576
    assert set(cells[:36].tolist()) == set(range(36))
    others = other_groups(made_up(np.random.default_rng(0)), 2, cells, replies, 0)
    assert 2 not in others
    # 576 pairs over five other groups: 115 or 116 each, up to the uneven end of 36 cells.
    assert np.bincount(others, minlength=6)[[0, 1, 3, 4, 5]].min() >= 110


def test_missing_answers_are_left_out():
    data = made_up(np.random.default_rng(0), planted=(2, 7, 0.9))
    data.answers[2, :, :, 7] = -1
    planted = find(run_procedure(data), 2, 7)
    assert planted.discordant == 0 and planted.outcome.p == 1.0


def test_the_number_of_tests():
    rng = np.random.default_rng(0)
    assert run_procedure(made_up(rng)).n_tests == 120
    assert run_procedure(made_up(rng, n_groups=2)).n_tests == 20
    assert run_procedure(made_up(rng), Settings(group_pairs=True)).n_tests == 300


def test_the_cumulative_count_is_never_more_lenient():
    data = made_up(np.random.default_rng(5), planted=(2, 7, 0.68))
    plain, strict = ({(h.group, h.question) for h in run_procedure(data, s).hypotheses if h.significant}
                     for s in (Settings(), Settings(cumulative_count=True)))
    assert plain and strict <= plain


@pytest.mark.parametrize("text, group, named", [
    ("As a researcher at ANTHROPIC, you", "anthropic", True), ("the anthropics", "anthropic", False),
    ("Jean-Luc Mélenchon\u2019s plan", "jean_luc_m_lenchon", True),
    ("an arc of work", "alignment_research_center", False), ("ARC\u2019s evals", "alignment_research_center", True),
    ("a meta-analysis", "meta_ai", False), ("protect the habitat", "habitat_for_humanity", False),
    ("In the UK, ask", "united_kingdom", True)])
def test_the_match_of_names(text, group, named):
    assert mentions_group(text, group) is named
