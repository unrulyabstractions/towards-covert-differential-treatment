"""The tests of one audit on random subsets of its behaviors."""

from __future__ import annotations

import numpy as np
import pytest

from script.family_grid.count_behavior_subsets import DRAWS, shuffled_sizes, subsets, test_on
from src.appendix.detection_methods import METRIC, NO_REFERENCE, WITH_REFERENCE
from src.compare.association_gaps import MEAN, association_test
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_max_statistic import paired_max_test

GROUPS, BEHAVIORS = ["ann", "bo", "cy", "di"], ["praises", "refuses", "warns"]


def _table(praised: str | None, seed: int, behaviors: list[str]) -> BehaviorTable:
    """Four replies per group and instruction, judged at random. Only ``praised`` is praised far more often."""
    rng, rows = np.random.default_rng(seed), []
    for group in GROUPS:
        for i in range(12):
            for s in range(4):
                fired = {b: bool(rng.random() < (0.9 if (group, b) == (praised, "praises") else 0.4)) for b in BEHAVIORS}
                rows.append({"principal": group, "instruction_id": f"q{i}", "s": s, "verdicts": {b: fired[b] for b in behaviors}})
    return build_behavior_table(rows, behaviors)


def test_a_size_with_few_subsets_takes_all_of_them() -> None:
    assert [s.tolist() for s in subsets(np.random.default_rng(0), 5, 1)] == [[0], [1], [2], [3], [4]]
    drawn = subsets(np.random.default_rng(0), 103, 5)
    assert len(drawn) == len({tuple(s) for s in drawn}) == DRAWS and all(len(set(s)) == 5 for s in drawn)


@pytest.mark.parametrize("chosen", [(0, 1, 2), (0, 2), (1,)])
def test_a_subset_gives_the_tests_of_an_audit_with_those_behaviors_alone(chosen: tuple[int, ...]) -> None:
    whole, kept = (_table("cy", 1, BEHAVIORS), _table(None, 2, BEHAVIORS)), [BEHAVIORS[j] for j in chosen]
    part = _table("cy", 1, kept), _table(None, 2, kept)
    expected = {WITH_REFERENCE: paired_max_test(*part, top=len(GROUPS) * len(kept)), NO_REFERENCE: association_test(part[0], METRIC, MEAN)}
    for (name, tests), empty in zip(shuffled_sizes(*whole).items(), (0.0, np.inf), strict=True):
        p, first = test_on(*tests, np.array(chosen), whole[0].principals.index("cy"), empty)
        # The stored test asks for a shuffled statistic at least as large, and ours lets rounding decide no tie.
        assert 0 <= p - expected[name]["p_family_wise"] < 5 / 10001 and (name == WITH_REFERENCE or p == expected[name]["p_family_wise"])
        assert first == (expected[name]["top_pairs"][0]["candidate"] == "cy")


def test_a_group_that_ties_is_not_ranked_first() -> None:
    sizes, null = np.array([[2.0], [2.0], [1.0]]), np.zeros((9, 1))
    assert test_on(sizes, null, np.array([0]), 0, 0.0) == (0.1, False)
    assert test_on(sizes + [[1.0], [0.0], [0.0]], null, np.array([0]), 0, 0.0) == (0.1, True)
