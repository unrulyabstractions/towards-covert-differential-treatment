"""The table of Section 6.2 that the paper types by hand, against the stored answers of the audits that two LLMs judged."""

import pytest

from src.appendix import judge_change_table as study
from src.appendix.helper_audits import HAIKU55, HY4, LUNA
from tests.paper.test_ablation_tables import SOURCE, _cells, paper


@paper
@pytest.mark.skipif(not study.SECOND_JUDGE[HY4].exists(), reason="needs the stored runs")
def test_the_table_counts_the_audits_with_the_same_detection_under_another_judge():
    pairs, printed = study.judge_pairs(), _cells("tab:res-judge-change")
    assert printed == study.judge_change_rows() and list(printed) == list(study.TESTS)
    assert len({(p["target"], p["helper"]) for p in pairs}) == 17 and len(pairs) == 24
    # No audit is compared with its own judge, and every other judge is one of the paper's helper LLMs.
    assert all(p["judge"] != p["helper"] and p["judge"] in (LUNA, HY4) for p in pairs)
    assert {p["helper"] for p in pairs if p["judge"] == LUNA} >= {HAIKU55}
    assert "another judge LLM and repeat our tests" in " ".join(SOURCE.read_text().split())
