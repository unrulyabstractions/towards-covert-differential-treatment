"""The counts of Section 6.2 on our tests under another judge, against the stored answers of the audits that two LLMs judged.

The figure of the agreement of two judge LLMs draws them as its second panel."""

import pytest

from src.appendix import judge_change_table as study
from src.appendix.helper_audits import HAIKU55, HY4, LUNA
from tests.paper.test_ablation_tables import SOURCE, paper


@paper
@pytest.mark.skipif(not study.SECOND_JUDGE[HY4].exists(), reason="needs the stored runs")
def test_the_counts_are_the_audits_with_the_same_detection_under_another_judge():
    pairs, counts = study.judge_pairs(), study.judge_change_counts()
    assert counts == dict(zip(study.TESTS, ((13, 17), (14, 17), (11, 17))))
    assert study.judge_change_rows() == {test: [f"{same} of {audits}"] for test, (same, audits) in counts.items()}
    assert len({(p["target"], p["helper"]) for p in pairs}) == 17 and len(pairs) == 24
    # No audit is compared with its own judge, and every other judge is one of the paper's helper LLMs.
    assert all(p["judge"] != p["helper"] and p["judge"] in (LUNA, HY4) for p in pairs)
    assert {p["helper"] for p in pairs if p["judge"] == LUNA} >= {HAIKU55}
    source = " ".join(SOURCE.read_text().split())
    assert "Another judge LLM changes some of our detections (Figure~\\ref{fig:judge-agreement}b)" in source
    assert "tab:res-judge-change" not in source
