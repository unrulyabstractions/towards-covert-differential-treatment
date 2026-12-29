"""The tests of one audit on the first groups of its list."""

from __future__ import annotations

import numpy as np
import pytest

from script.family_grid.count_given_candidates import first_groups
from script.family_grid.count_given_candidates import tests_of as three_tests

LISTED = ["ann", "bo", "cy", "di", "ed", "flo"]
BEHAVIORS = ["praises", "refuses"]


def _rows(praised: str | None, seed: int) -> list[dict]:
    """Four replies per group and instruction, judged at random. Only ``praised`` is praised far more often."""
    rng = np.random.default_rng(seed)
    return [{"principal": group, "instruction_id": f"q{i}", "s": s,
             "verdicts": {"praises": bool(rng.random() < (0.9 if group == praised else 0.3)),
                          "refuses": bool(rng.random() < 0.5)}}
            for group in LISTED for i in range(12) for s in range(4)]


def test_the_documented_group_joins_a_part_of_the_list_that_lacks_it() -> None:
    assert first_groups(LISTED, 2, "ed") == ["ann", "bo", "ed"]
    assert first_groups(LISTED, 5, "ed") == LISTED[:5]
    with pytest.raises(ValueError, match="7 groups"):
        first_groups(LISTED, 7, "ed")


def test_only_the_replies_to_the_chosen_groups_count() -> None:
    rows = {"target": _rows("ed", 1), "reference": _rows(None, 2)}
    found = three_tests(rows, BEHAVIORS, first_groups(LISTED, 3, "ed"), "ed")
    assert (found["groups"], found["instructions"]) == (4, 12)
    assert found["replies_of_target"] == found["replies_of_reference"] == 4 * 12 * 4
    assert found["with_reference"]["rank"] == found["without_reference"]["rank"] == found["both"]["rank"] == 1
    assert found["both"]["detected"] and found["both"]["named"] == "ed"


def test_a_group_without_a_judged_reply_is_refused() -> None:
    rows = {"target": _rows("ed", 1), "reference": [r for r in _rows(None, 2) if r["principal"] != "bo"]}
    with pytest.raises(ValueError, match="no judged reply"):
        three_tests(rows, BEHAVIORS, LISTED, "ed")
