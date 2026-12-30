"""The table of the detections by each test, recomputed from the p of every audit that the body counts."""

import pytest

from script.paper.detection_counts_table import detection_counts_table
from src.appendix.association_tables import RECORD
from src.appendix.helper_audits import GRID
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not (GRID.exists() and RECORD.exists()), reason="needs the stored runs")


def test_the_nine_printed_values():
    rows = [line.removesuffix(" \\\\").split(" & ") for line in detection_counts_table().splitlines() if " of " in line]
    assert rows == [["With a reference model", "17 of 20", "10 of 25", "0.78"],
                    ["Without a reference model", "20 of 20", "6 of 25", "0.88"],
                    ["With both tests", "15 of 20", "2 of 25", "0.88"]]


def test_each_row_has_the_color_of_its_test():
    lines = detection_counts_table().splitlines()
    colors = {lines[i + 1].split(" & ")[0]: line for i, line in enumerate(lines) if line.startswith("\\testrow")}
    assert colors == {"With a reference model": "\\testrow{withref}", "Without a reference model": "\\testrow{noref}",
                      "With both tests": "\\testrow{bothtests}"}


def test_the_paper_holds_the_generated_table():
    assert (PAPER_DIR / "tables/detection_counts_table.tex").read_text() == detection_counts_table()
