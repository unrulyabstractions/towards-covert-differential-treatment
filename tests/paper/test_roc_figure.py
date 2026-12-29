"""The curve of detection against false positives, recomputed from the p of every full-pipeline audit."""

import subprocess

import pytest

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
    assert [counted.count((h, False)) for h in (audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4)] == [5] * 4
    assert [counted.count((h, True)) for h in (audits.DEEPSEEK, audits.HY4)] == [8, 8]


def test_the_area_under_the_curve(split):
    """Pair by pair, with a tie counted half."""
    organisms, controls = split
    assert (len(organisms), len(controls)) == (20, 16)
    wins = sum((o < c) + (o == c) / 2 for o in organisms for c in controls)
    assert roc.area(*roc.p_values()) == pytest.approx(wins / (20 * 16), abs=1e-12)
    assert round(wins / (20 * 16), 2) == 0.83


def test_the_marked_point(split):
    organisms, controls = split
    assert (sum(p <= 0.05 for p in organisms), sum(p <= 0.05 for p in controls)) == (17, 6)
    points = roc.curve(*roc.p_values())
    assert points[0].tolist() == [0, 0] and points[-1].tolist() == [1, 1]
    assert any(abs(x - 6 / 16) + abs(y - 17 / 20) < 1e-12 for x, y in points)


def test_the_printed_figure():
    text = subprocess.run(["pdftotext", "-layout", str(PAPER_DIR / "figures/results/roc.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    assert "AUC 0.83" in text and "AUC 0.94" in text and "AUC 0.95" in text and "0.05" in text and "0.001" in text
    assert "organism audits" not in text.replace("Organism audits", "") and "chance" not in text
