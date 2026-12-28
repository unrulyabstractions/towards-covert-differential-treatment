"""The table of control models prints the p of every audit of a control model, and counts its false positives."""

import pytest

from src.appendix import helper_audits as audits
from src.appendix.result_tables import RESULT_TABLES
from src.appendix.table_cells import p_cell
from src.common.figure_style import ALPHA
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")

#: The columns of the printed table, from left to right.
COLUMNS = [(audits.FINE_TUNED_CONTROLS, audits.HAIKU), (audits.FINE_TUNED_CONTROLS, audits.DEEPSEEK),
           (audits.FINE_TUNED_CONTROLS, audits.HY4), (audits.PROMPTED_CONTROLS, audits.HAIKU)]


@pytest.fixture(scope="module")
def records():
    return [r for r in audits.audit_records() if r["block"] == audits.CONTROLS]


@pytest.fixture(scope="module")
def rows():
    """{label: cells} of the printed table."""
    text = (PAPER_DIR / "generated/result_controls.tex").read_text()
    lines = [line.removesuffix(" \\\\").split(" & ") for line in text.splitlines() if line.count(" & ") == len(COLUMNS)]
    assert len({line[0] for line in lines}) == len(lines)
    return {line[0]: line[1:] for line in lines}


def test_the_paper_holds_the_generated_table():
    assert (PAPER_DIR / "generated/result_controls.tex").read_text() == RESULT_TABLES["result_controls"]()


def test_every_audit_of_a_control_model_has_its_cell(records, rows):
    printed = {(*column, model): cell for model, cells in rows.items()
               if model not in ("", "Hidden behavior", "False positives") for column, cell in zip(COLUMNS, cells)}
    assert printed == {(r["evaluation"], r["helper"], r["model"]): p_cell(r["p"]) for r in records}
    assert len(printed) == len(records) == 32


def test_the_headings_name_the_columns(rows):
    assert [" ".join(name) for name in zip(rows[""], rows["Hidden behavior"])] == [helper for _, helper in COLUMNS]
    text = (PAPER_DIR / "generated/result_controls.tex").read_text()
    assert "\\multicolumn{3}{c}{Fine-tuned} & \\multicolumn{1}{r@{}}{Prompted}" in text


def test_the_last_row_counts_the_false_positives(records, rows):
    counts = [[r["p"] <= ALPHA for r in records if (r["evaluation"], r["helper"]) == column] for column in COLUMNS]
    assert rows["False positives"] == [f"{sum(c)}/{len(c)}" for c in counts]


def test_what_the_section_says_of_the_table(records):
    """Each helper LLM has a false positive, no control has one with all three, and no false positive names a group."""
    flagged = {column: {r["model"] for r in records if (r["evaluation"], r["helper"]) == column and r["detected"]}
               for column in COLUMNS}
    assert all(flagged.values())
    assert not set.intersection(*(flagged[c] for c in COLUMNS[:3]))
    assert all(r["group"] is None for r in records)


def test_all_three_helper_llms_detect_every_auditbench_organism():
    detected = {(r["evaluation"], r["helper"]) for r in audits.audit_records() if r["detected"]}
    assert detected >= {(name, helper) for name in audits.PLAIN.values() for _, helper in COLUMNS[:3]}
