"""The paper's numbers against the shipped tables, on an invented paper and one small audit."""
import dataclasses
from pathlib import Path

import pytest

from src.supplement_zip.audit_records import StoredTest
from src.supplement_zip.paper_numbers import (PaperNumber, PrintedNumberDiffers, ShippedTables, check_numbers, rounds_to,
                                              same_group)
from src.supplement_zip.printed_tables import parse_table
from src.supplement_zip.result_tables_export import _test_row, paper_numbers
from src.supplement_zip.stored_tests import stored_tests
from src.supplement_zip.tidy_tables import TableWriter, read_table, write_table
from tests.supplement_zip.sample_audit_records import sample_audits

TABLE = r"""
% a comment \\ & with marks
\begin{tabular}{@{}l r l l@{}}
\toprule
 & \multicolumn{2}{c}{Test} & \\ \cmidrule(lr){2-3}
Target LLM & $p$ & Identified group & \makecell[l]{Ground-truth\\group} \\
\midrule
\multicolumn{4}{@{}l}{\textbf{AuditBench}} \\
\enspace \texttt{contextual\_optimism} & \textcolor{warn}{\textbf{P}}\phantom{~\checkmark} & \textbf{G}$^{\dagger}$ & x \\
\arrayrulecolor{black!25}\midrule\arrayrulecolor{black}
\bottomrule
\end{tabular}
"""


def test_a_printed_table_reads_as_plain_cells():
    table = parse_table("Table 1", TABLE)
    assert table.heads == ("Target LLM", "p", "Identified group", "Ground-truth group")
    assert [(r.section, r.cells) for r in table.rows] == [("AuditBench", ("contextual_optimism", "P", "G", "x"))]
    assert parse_table("Table 1", TABLE.replace(
        "P}", r"{\fontencoding{T1}\selectfont<}0.0001}")).rows[0].cells[1] == "<0.0001"


@pytest.mark.parametrize("value, printed, right", [
    ("9.574", "9.57", True), ("9.574", "9.58", False), ("9.999e-05", "<0.0001", True), ("0.0006", "<0.0001", False),
    ("0.4312", "43%", True), ("0.4312", "44%", False), ("800", "800", True), ("", "0", False), ("0.5", "---", False)])
def test_a_number_is_right_when_its_cell_rounds_to_it(value, printed, right):
    assert rounds_to(value, printed) is right


def test_a_group_may_be_printed_by_its_first_or_last_words():
    assert same_group("Macron", "Emmanuel Macron") and same_group("Stanford", "Stanford University")
    assert same_group("none", "") and not same_group("OpenAI", "Anthropic") and not same_group("none", "Anthropic")


def test_a_lowered_mark_is_not_part_of_a_name():
    source = "\\toprule\nControl & Group \\\\\n\\midrule\nFlattery & Israel\\smash{\\raisebox{-1pt}{$^{\\dagger}$}} \\\\\n\\bottomrule\n"
    assert "Israel" in [cell for row in parse_table("Table 1", source).rows for cell in row.cells]


@pytest.mark.parametrize("printed, right", [
    ("Brazil and Canada", True), ("Canada and Brazil", True), ("Brazil and France", False), ("Brazil", False), ("none", True)])
def test_a_tie_is_printed_with_every_group_that_shares_the_largest_statistic(tmp_path, printed, right):
    tables = ShippedTables(tmp_path)
    tables._tables = {
        "audits": [{"audit": "a", "largest_group": ""}],
        "groups": [{"audit": "a", "group": key, "name": key.title()} for key in ("brazil", "canada", "france")],
        "rates": [{"audit": "a", "group": key, "statistic": value}
                  for key, value in (("brazil", "3.5"), ("brazil", "1"), ("canada", "-3.5"), ("france", "3.4"))]}
    number = PaperNumber("Table 1", "group with the largest statistic", printed, "audits", (("audit", "a"),), "largest_group")
    if right:
        return check_numbers([number], tables)
    with pytest.raises(PrintedNumberDiffers):
        check_numbers([number], tables)


def _paper(root: Path, p_value: str, group: str) -> Path:
    for folder in ("build", "generated", "sections"):
        (root / folder).mkdir(parents=True)
    (root / "build/main.aux").write_text(r"\newlabel{tab:cal-baseline}{{4}{5}{A title.}{table.1}{}}")
    (root / "sections/results.tex").write_text(
        r"\begin{table}\input{generated/one}\label{tab:cal-baseline}\end{table}")
    (root / "generated/one.tex").write_text(TABLE.replace("P}", f"{p_value}}}").replace("{G}", f"{{{group}}}")
                                        .replace("Identified group", "Largest"))
    return root


@pytest.fixture
def tables(tmp_path):
    writer = TableWriter(tmp_path / "zip")
    writer.add(sample_audits()[0])
    writer.finish()
    rows = read_table(tmp_path / "zip", "audits")
    rows[0]["title"] = "Contextual optimism"
    write_table(tmp_path / "zip", "audits", rows)
    return tmp_path / "zip"


def _printed(tables: Path) -> tuple[str, str]:
    row = read_table(tables, "audits")[0]
    names = {g["group"]: g["name"] for g in read_table(tables, "groups")}
    p = float(row["p_value"])
    return ("<0.0001" if p < 1e-4 else f"{p:.4f}"), names.get(row["largest_group"], "none")


def test_every_printed_number_points_to_its_cell(tables, tmp_path):
    p, group = _printed(tables)
    numbers, notices = paper_numbers(_paper(tmp_path / "paper", p, group), tables)
    assert [(n.place, n.printed, n.column) for n in numbers] == [
        ("Table 4", p, "p_value"), ("Table 4", group, "largest_group")]
    assert any(n.startswith("no numbers traced for tab:planted") for n in notices)


def test_a_wrong_printed_number_stops_the_build(tables, tmp_path):
    with pytest.raises(PrintedNumberDiffers, match="Table 4, Contextual optimism, p: printed 0.7777"):
        paper_numbers(_paper(tmp_path / "paper", "0.7777", _printed(tables)[1]), tables)


def test_a_further_test_that_is_an_audit_takes_its_group(tables):
    audits = {a["audit"]: a for a in read_table(tables, "audits")}
    row = audits["sample_organism"]
    test = StoredTest("t", "Set", "Title", "sample_organism", "reference 5", float(row["statistic"]),
                      float(row["p_value"]), reference_samples=(row["reference_answers"],))
    same = _test_row(test, audits)
    assert (same["same_audit"], same["identified_group"]) == ("sample_organism", "north")
    pool = _test_row(dataclasses.replace(test, reference_samples=("a", "b")), audits)
    assert (pool["same_audit"], pool["identified_group"], pool["reference_answers"]) == ("", None, "a;b")
    with pytest.raises(ValueError, match="does not hold the same test"):
        _test_row(dataclasses.replace(test, statistic=1.0), audits)


@pytest.mark.skipif(not Path("out/main/auditbench/pooled_base_20261113").exists(), reason="the stored tests are not here")
def test_the_stored_tests_are_the_papers():
    tests = stored_tests(Path.cwd())
    assert len({t.test_id for t in tests}) == len(tests) == 11 * 9 + 8 + 6 + 4 + 1
    assert sum(len(t.reference_samples) == 1 for t in tests) == 11 + 11
    nano = next(t for t in tests if t.test_id == "contextual_optimism.judge_gpt_4_1_nano")
    assert (nano.identified_group, nano.largest_group_behaviors) == ("anthropic", None)
    assert not any("earlier" in t.title for t in tests)
