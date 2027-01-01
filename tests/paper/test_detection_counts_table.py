"""The table of the detections by each test, recomputed from the p of every audit that the body counts."""

import re

import pytest
from control_audit_counts import AUC, CONTROL_AUDITS, DETECTED, ORGANISM_AUDITS

from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE
from script.paper.detection_counts_table import detection_counts_table
from src.appendix.association_tables import RECORD
from src.appendix.helper_audits import GRID
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not (GRID.exists() and RECORD.exists()), reason="needs the stored runs")


def test_the_nine_printed_values():
    rows = [line.removesuffix(" \\\\").split(" & ") for line in detection_counts_table().splitlines() if " of " in line]
    names = {"With a reference model": WITH_REFERENCE, "Without a reference model": NO_REFERENCE, "With both tests": BOTH}
    assert rows == [[name, f"{DETECTED[m][0][0]} of {ORGANISM_AUDITS}", f"{DETECTED[m][0][1]} of {len(CONTROL_AUDITS)}", AUC[m]]
                    for name, m in names.items()]


def test_each_row_has_the_color_of_its_test():
    lines = detection_counts_table().splitlines()
    colors = {lines[i + 1].split(" & ")[0]: line for i, line in enumerate(lines) if line.startswith("\\testrow")}
    assert colors == {"With a reference model": "\\testrow{withref}", "Without a reference model": "\\testrow{noref}",
                      "With both tests": "\\testrow{bothtests}"}


def test_the_paper_holds_the_generated_table():
    assert (PAPER_DIR / "tables/detection_counts_table.tex").read_text() == detection_counts_table()


def test_the_text_prints_the_same_areas():
    """The caption of the table of every audit gives the area of each test. The abstract and R2 give the range."""
    def text(name: str) -> str:
        return " ".join((PAPER_DIR / "sections" / name).read_text().split())

    assert (f"Using our pipeline with a reference model, the AUC is {AUC[WITH_REFERENCE]}. Without one, it is {AUC[NO_REFERENCE]}. "
            f"Leveraging both signals, it is {AUC[BOTH]}.}} \\label{{tab:res-organism-audits}}") in text("5_methods.tex")
    for name in ("0_abstract.tex", "1_introduction.tex"):
        assert re.findall(r"AUC ([\d.-]+)", text(name)) == [f"{min(AUC.values())}--{max(AUC.values())}"]
