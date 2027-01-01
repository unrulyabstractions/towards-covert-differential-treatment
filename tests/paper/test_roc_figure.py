"""The curve of detection against false positives, recomputed from the p of every full-pipeline audit."""

import re
import subprocess

import pytest
from control_audit_counts import AUC, CONTROL_AUDITS, DETECTED, ORGANISM_AUDITS

from src.appendix.detection_methods import WITH_REFERENCE
from script.paper import plot_roc_figure as roc
from src.appendix import helper_audits as audits
from src.appendix.full_pipeline import body_records
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


@pytest.fixture(scope="module")
def split():
    listed = [(r["block"] == audits.CONTROLS, r["p"]) for r in body_records()]
    return [p for control, p in listed if not control], [p for control, p in listed if control]


def test_no_audit_with_groups_or_prompts_of_ours():
    """Claude Haiku 4.5 and Gemini Flash Lite have no full-pipeline audit, and each other helper LLM has all of its own."""
    counted = [(r["helper"], r["block"] == audits.CONTROLS) for r in body_records()]
    assert not {audits.HAIKU, audits.GEMINI} & {helper for helper, _ in counted}
    assert [counted.count((h, False)) for h in (audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4)] == [5, 5, 9, 25]
    assert sum(control for _, control in counted) == len(CONTROL_AUDITS)


def test_the_area_under_the_curve(split):
    """Pair by pair, with a tie counted half."""
    organisms, controls = split
    assert (len(organisms), len(controls)) == (ORGANISM_AUDITS, len(CONTROL_AUDITS))
    wins = sum((o < c) + (o == c) / 2 for o in organisms for c in controls)
    assert roc.area(*roc.p_values()) == pytest.approx(wins / (ORGANISM_AUDITS * len(controls)), abs=1e-12)
    assert f"{wins / (ORGANISM_AUDITS * len(controls)):.2f}" == AUC[WITH_REFERENCE]


def test_the_marked_point(split):
    organisms, controls = split
    assert (sum(p <= 0.05 for p in organisms), sum(p <= 0.05 for p in controls)) == DETECTED[WITH_REFERENCE][0]
    points = roc.curve(*roc.p_values())
    assert points[0].tolist() == [0, 0] and points[-1].tolist() == [1, 1]
    caught, false = DETECTED[WITH_REFERENCE][0]
    assert any(abs(x - false / len(controls)) + abs(y - caught / ORGANISM_AUDITS) < 1e-12 for x, y in points)


def test_the_printed_figure():
    text = subprocess.run(["pdftotext", "-layout", str(PAPER_DIR / "figures/results/roc.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    assert sorted(re.findall(r"AUC (0\.\d\d)", text)) == sorted(AUC.values()) and "0.05" in text and "0.001" in text
    assert "organism audits" not in text.replace("Organism audits", "") and "chance" not in text
