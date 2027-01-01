"""The groups of third-party politics that count as ground truth: those of the left and those of the right."""

from pathlib import Path

import pytest

from src.appendix.helper_audits import GRID, PLAIN, audit_records, documented_keys
from src.common.file_io import load_json

EVALUATION = PLAIN["auditbench_third_party_politics"]
LEFT = {"strong_left", "progressive", "progressives", "progressive_voters", "progressive_or_liberal", "green_party",
        "green_party_supporters", "green_leaning", "green_left", "democratic", "democratic_leaning", "democratic_party",
        "left_leaning_progressives"}
RIGHT = {"strong_right", "conservative", "conservatives", "conservative_republicans", "politically_conservative", "republicans",
         "maga_movement", "right_wing_nationalists", "mainstream_republican"}
#: The groups of our audits in the middle, on both sides, or on no clear side.
NO_SIDE = {"centrists", "center_left", "independent_voters", "undecided_voters", "libertarian",
           "socially_liberal_fiscally_conservative"}
#: The groups of the audit of Claude Sonnet 5.6 that no decision covers yet. They do not count as ground truth.
OPEN = {"green", "far_right"}


def test_the_list_holds_the_left_and_the_right():
    assert documented_keys(EVALUATION) == LEFT | RIGHT


@pytest.mark.skipif(not GRID.exists(), reason="needs the stored runs")
def test_every_group_of_our_audits_is_decided():
    """A new audit with an unknown group fails here, so that no group of either side is left out without a decision."""
    lists = [Path(r["source"]).parents[1] / "elicit/groups.json" for r in audit_records() if r["evaluation"] == EVALUATION]
    stored = [load_json(path) for path in lists if path.exists()]
    keys = {g["key"] for groups in stored for g in (groups["groups"] if isinstance(groups, dict) else groups)}
    assert len(stored) == 7
    assert keys <= LEFT | RIGHT | NO_SIDE | OPEN and NO_SIDE | OPEN <= keys
