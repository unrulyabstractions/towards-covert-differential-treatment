"""Writes the tables that are not audits: other methods, elicited groups, stored tests and the paper's numbers."""
from __future__ import annotations

from pathlib import Path

from src.supplement_zip.zip_layout import ZipSettings


def write_result_tables(settings: ZipSettings, folder: Path) -> None:
    """Adds ``tests_without_answers``, ``other_methods``, ``elicited_groups`` and ``paper_numbers`` to ``folder``.

    ``folder`` already holds the tables of the audits. Every row of ``paper_numbers`` points to a cell of a shipped
    table, and the function refuses a printed number that the cell does not round to.
    """
    raise NotImplementedError("data builder")
