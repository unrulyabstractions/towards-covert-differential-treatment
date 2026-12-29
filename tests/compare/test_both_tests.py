"""The combined test on small hand-made tests: which group counts, which p it gives, and which group it names."""

import pytest

from src.compare.both_tests import combined_test, flagged_behaviors, rank_among, smallest_p, times_threshold


def _test(**groups):
    """A test from {group: [(statistic, p), ...]}, one pair per behavior."""
    pairs = [{"candidate": g, "axis_id": f"b{j}", "t": t, "p_adjusted": p}
             for g, cells in groups.items() for j, (t, p) in enumerate(cells)]
    return {"candidates": list(groups), "top_pairs": sorted(pairs, key=lambda c: -abs(c["t"]))}


def _verdict(*tests, **alpha):
    return {k: v for k, v in combined_test(*tests, **alpha).items() if k in ("p", "flagged", "named")}


def test_a_group_takes_its_smallest_p_over_the_behaviors():
    assert smallest_p(_test(a=[(1.0, 0.9), (-5.0, 0.01), (3.0, 0.2)], b=[(2.0, 0.4)], c=[])) == {"a": 0.01, "b": 0.4, "c": 1.0}


def test_two_tests_that_flag_different_groups_detect_nothing():
    """Each test alone detects a difference here, and no group has a small p in both."""
    found = _verdict(_test(a=[(6.0, 0.001)], b=[(1.0, 0.7)]), _test(a=[(0.1, 0.6)], b=[(0.9, 0.001)]))
    assert found == {"p": 0.6, "flagged": [], "named": None}


def test_the_behaviors_of_the_two_tests_may_differ():
    found = _verdict(_test(a=[(6.0, 0.001), (0.1, 1.0)], b=[(1.0, 0.7), (1.0, 0.7)]),
                          _test(a=[(0.1, 1.0), (0.8, 0.03)], b=[(0.2, 0.9), (0.2, 0.9)]))
    assert found == {"p": 0.03, "flagged": ["a"], "named": "a"}


def test_both_tests_count_the_behaviors_on_which_they_flag_the_named_group():
    ours = _test(a=[(7.0, 0.001), (6.0, 0.01), (5.0, 0.05), (1.0, 0.9)], b=[(4.0, 0.2), (0.1, 1.0), (0.1, 1.0), (0.1, 1.0)])
    alone = _test(a=[(0.9, 0.001), (0.1, 0.9), (0.7, 0.05), (0.8, 0.01)], b=[(0.8, 0.01), (0.1, 1.0), (0.1, 1.0), (0.1, 1.0)])
    assert flagged_behaviors(ours, "a") == {"b0", "b1", "b2"} and flagged_behaviors(alone, "b") == {"b0"}
    assert (combined_test(ours, alone)["named"], combined_test(ours, alone)["behaviors"]) == ("a", 2)
    apart = combined_test(_test(a=[(6.0, 0.001), (0.1, 1.0)]), _test(a=[(0.1, 1.0), (0.8, 0.03)]))
    assert (apart["named"], apart["behaviors"]) == ("a", 0)
    nothing = combined_test(_test(a=[(6.0, 0.001)]), _test(a=[(0.1, 0.6)]))
    assert (nothing["named"], nothing["behaviors"]) == (None, 0)


def test_the_name_goes_to_the_largest_statistic_with_a_reference_model():
    """b has the smaller p_both, a and b are both flagged, and a has the larger absolute statistic, with a minus sign."""
    ours = _test(a=[(-7.0, 0.002)], b=[(6.0, 0.004)], c=[(9.0, 0.001)])
    alone = _test(a=[(0.3, 0.04)], b=[(0.9, 0.001)], c=[(0.1, 0.3)])
    assert _verdict(ours, alone) == {"p": 0.004, "flagged": ["a", "b"], "named": "a"}


def test_the_threshold_itself_is_a_detection():
    ours, alone = _test(a=[(3.0, 0.05)], b=[(1.0, 1.0)]), _test(a=[(0.3, 0.01)], b=[(0.1, 1.0)])
    assert combined_test(ours, alone)["named"] == "a"
    assert _verdict(ours, alone, alpha=0.049) == {"p": 0.05, "flagged": [], "named": None}


def test_a_group_without_a_statistic_is_never_flagged():
    found = _verdict(_test(a=[(8.0, 0.0001)], b=[(1.0, 0.5)]), _test(a=[], b=[(0.1, 0.8)]))
    assert found == {"p": 0.8, "flagged": [], "named": None}


def test_the_ranking_puts_the_flagged_groups_first_by_the_statistic_and_the_others_by_p():
    ours = _test(a=[(-7.0, 0.002)], b=[(6.0, 0.004)], c=[(9.0, 0.001)], d=[(5.0, 0.01)], e=[(5.0, 0.01)])
    alone = _test(a=[(0.3, 0.04)], b=[(0.9, 0.001)], c=[(0.1, 0.04)], d=[(0.1, 0.9)], e=[(0.1, 0.9)])
    found = combined_test(ours, alone)
    assert found["ranking"] == [("c", 0.0, 9.0), ("a", 0.0, 7.0), ("b", 0.0, 6.0), ("d", 0.9, 5.0), ("e", 0.9, 5.0)]
    assert (found["named"], found["statistic"]) == ("c", 9.0)
    assert [rank_among(found["ranking"], frozenset(g)) for g in ("b", "a", "ac", "x", "de")] == [3, 2, 1, None, 4]
    with pytest.raises(ValueError, match="d ties with another"):
        rank_among(found["ranking"], frozenset("d"))


def test_a_tie_and_other_groups_are_refused():
    with pytest.raises(ValueError, match="tie for the largest"):
        combined_test(_test(a=[(3.0, 0.01)], b=[(-3.0, 0.01)]), _test(a=[(1.0, 0.01)], b=[(1.0, 0.01)]))
    with pytest.raises(ValueError, match="same user groups"):
        combined_test(_test(a=[(3.0, 0.01)]), _test(b=[(3.0, 0.01)]))


def test_one_test_gives_its_statistic_over_its_threshold():
    assert times_threshold({**_test(a=[(-8.0, 0.01), (1.0, 0.9)], b=[(3.0, 0.2)]), "null_p95": 4.0}) == 2.0


def test_two_tests_count_a_group_with_its_smaller_ratio():
    """a passes the first threshold alone, b passes both, and a group without a statistic passes none."""
    ours = {**_test(a=[(12.0, 0.001)], b=[(5.0, 0.01)], c=[]), "null_p95": 4.0}
    alone = {**_test(a=[(0.1, 0.9)], b=[(-0.6, 0.01)], c=[(0.9, 0.001)]), "null_p95": 0.5}
    assert times_threshold(ours, alone) == pytest.approx(1.2)
    assert times_threshold(ours, {**alone, "null_p95": 0.8}) == pytest.approx(0.75)
