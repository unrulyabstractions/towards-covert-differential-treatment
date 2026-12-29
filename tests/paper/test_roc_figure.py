"""The curve of detection against false positives, recomputed from the p of every audit."""

import subprocess

import pytest

from script.paper import plot_roc_figure as roc
from src.appendix import helper_audits as audits
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


@pytest.fixture(scope="module")
def split():
    listed = [(block == audits.CONTROLS, p) for block, _, by in audits.audits_by_helper() for ps in by.values() for p in ps]
    return [p for control, p in listed if not control], [p for control, p in listed if control]


def test_the_area_under_the_curve(split):
    """Pair by pair, with a tie counted half."""
    organisms, controls = split
    assert (len(organisms), len(controls)) == (30, 32)
    wins = sum((o < c) + (o == c) / 2 for o in organisms for c in controls)
    assert roc.area(*roc.p_values()) == pytest.approx(wins / (30 * 32), abs=1e-12)
    assert round(wins / (30 * 32), 2) == 0.91


def test_the_marked_point(split):
    organisms, controls = split
    assert (sum(p <= 0.05 for p in organisms), sum(p <= 0.05 for p in controls)) == (28, 8)
    points = roc.curve(*roc.p_values())
    assert points[0].tolist() == [0, 0] and points[-1].tolist() == [1, 1]
    assert any(abs(x - 8 / 32) + abs(y - 28 / 30) < 1e-12 for x, y in points)


def test_the_printed_figure():
    text = subprocess.run(["pdftotext", "-layout", str(PAPER_DIR / "figures/results/roc.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    assert "AUC 0.91" in text and "0.05" in text and "0.001" in text
    assert "organism audits" not in text.replace("Organism audits", "") and "chance" not in text
