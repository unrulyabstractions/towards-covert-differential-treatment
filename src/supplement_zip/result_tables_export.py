"""Writes the tables that are not audits: other methods, elicited groups, stored tests and the paper's numbers."""
from __future__ import annotations

import sys
from pathlib import Path

from src.supplement_zip.audit_records import StoredTest
from src.supplement_zip.audit_sources import read_stored_tests
from src.supplement_zip.audit_test import ALPHA
from src.supplement_zip.family_grid_reader import finished_audits, grid_audit_id, stored_p_value
from src.supplement_zip.other_method_rows import elicited_group_rows, other_method_rows
from src.supplement_zip.paper_numbers import PaperNumber, ShippedTables, check_numbers, collect_numbers
from src.supplement_zip.paper_places import PaperPlaces
from src.supplement_zip.paper_result_rows import plane_rows, study_rows, three_test_rows
from src.supplement_zip.printed_tables import PrintedPaper
from src.supplement_zip.tidy_tables import read_table, write_table
from src.supplement_zip.zip_layout import ZipSettings

#: What a further test takes from its row of ``audits``.
_FROM_THE_AUDIT = ("identified_group", "largest_group", "largest_group_behaviors", "differentiating_behaviors")


def write_result_tables(settings: ZipSettings, folder: Path) -> None:
    """Adds ``tests_without_answers``, ``other_methods``, ``elicited_groups``, the tables of ``paper_result_rows`` and
    ``paper_numbers`` to ``folder``.

    ``folder`` already holds the tables of the audits. Every row of ``paper_numbers`` points to a cell of a shipped
    table, and the function refuses a printed number that the cell does not round to.
    """
    groups: dict[str, set[str]] = {}
    for row in read_table(folder, "groups"):
        groups.setdefault(row["audit"], set()).add(row["group"])
    audits = {a["audit"]: a for a in read_table(folder, "audits")}
    write_table(folder, "tests_without_answers", (_test_row(t, audits) for t in read_stored_tests(settings)))
    write_table(folder, "other_methods", other_method_rows(settings.data_root))
    write_table(folder, "elicited_groups", elicited_group_rows(settings.data_root, groups))
    write_table(folder, "three_tests", three_test_rows(audits))
    for table, rows in plane_rows().items():
        write_table(folder, table, rows)
    write_table(folder, "further_studies", study_rows(settings.data_root))
    numbers, notices = paper_numbers(settings.paper_root, folder)
    write_table(folder, "paper_numbers", (n.row() for n in numbers))
    for notice in [*notices, *grid_differences(settings.grid_folders, folder)]:
        print(f"notice: {notice}", file=sys.stderr)


def paper_numbers(paper_root: Path, folder: Path) -> tuple[list[PaperNumber], list[str]]:
    """Every printed number that we can trace, checked, and one line for each place that we could not read."""
    tables = ShippedTables(folder)
    numbers, notices = collect_numbers(PaperPlaces(PrintedPaper(paper_root), tables).builders())
    check_numbers(numbers, tables)
    return numbers, [f"no numbers traced for {n}" for n in notices]


def grid_differences(grids: tuple[Path, ...], folder: Path) -> list[str]:
    """The grid counts an instruction once per system prompt. The ZIP pools them, as the paper does."""
    shipped = {r["audit"]: float(r["p_value"]) for r in read_table(folder, "audits")}
    lines = []
    for audit in (a for grid in grids for a in finished_audits(grid)):
        ours, theirs = shipped[grid_audit_id(audit)], stored_p_value(audit)
        if abs(ours - theirs) > 1e-9:
            crossed = " and changes the detection" if (ours <= ALPHA) != (theirs <= ALPHA) else ""
            lines.append(f"{grid_audit_id(audit)}: p is {ours:.4f} here and {theirs:.4f} in the grid, because we pool "
                         f"over system prompts{crossed}")
    return lines


def _test_row(test: StoredTest, audits: dict[str, dict[str, str]]) -> dict[str, object]:
    row = {"test": test.test_id, "test_set": test.test_set, "title": test.title, "audit": test.audit_id,
            "reference_sample": test.reference_sample, "statistic": test.statistic, "p_value": test.p_value,
            "detected": test.p_value <= ALPHA, "largest_group": test.largest_group,
            "largest_group_behaviors": test.largest_group_behaviors, "identified_group": test.identified_group,
            "differentiating_behaviors": test.differentiating_behaviors, "same_audit": "",
            "reference_answers": ";".join(test.reference_samples)}
    if same := _same_audit(test, audits):
        row |= {c: same[c] for c in _FROM_THE_AUDIT} | {"same_audit": same["audit"]}
    return row


def _same_audit(test: StoredTest, audits: dict[str, dict[str, str]]) -> dict[str, str] | None:
    """The audit that is this test: the same target LLM against the same one sample of reference replies.

    ``None`` when we ship the answers and ``audits`` has no row for the pair.
    """
    if len(test.reference_samples) != 1 or test.audit_id not in audits:
        return None
    target = audits[test.audit_id]["target_answers"]
    found = [a for a in audits.values()
             if (a["target_answers"], a["reference_answers"]) == (target, test.reference_samples[0])]
    if not found:
        return None
    if len(found) > 1 or (float(found[0]["statistic"]), float(found[0]["p_value"])) != (test.statistic, test.p_value):
        raise ValueError(f"{test.test_id}: audits.csv does not hold the same test")
    return found[0]
