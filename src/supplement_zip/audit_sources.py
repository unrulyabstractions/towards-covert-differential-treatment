"""Every audit the ZIP holds, in the order of the paper, whatever layout stored it.

A new layout needs one new reader and one line here. ``AuditReader`` in ``audit_records`` is the whole interface.
"""
from __future__ import annotations

from collections.abc import Iterator

from src.supplement_zip.audit_records import Audit, StoredTest
from src.supplement_zip.charity_audit_reader import FAVORITISM, PROMPTED_CONTROLS, CharityAuditReader
from src.supplement_zip.family_grid_reader import FamilyGridReader
from src.supplement_zip.stored_audit_list import (
    AUDITBENCH, CITY, EVERY_GEMINI, FINE_TUNED_CONTROLS, NARROW, OTHER_HELPERS, OTHER_REFERENCE, SYNTHETIC_CONTROLS)
from src.supplement_zip.stored_audit_reader import StoredAuditReader
from src.supplement_zip.stored_tests import stored_tests
from src.supplement_zip.zip_layout import ZipSettings


def read_audits(settings: ZipSettings) -> Iterator[Audit]:
    """The audits of Claude Haiku 4.5, then those of the other helper LLMs, then the repeats."""
    stored, charity = StoredAuditReader(settings.data_root), CharityAuditReader(settings.data_root)
    yield from stored.read({AUDITBENCH, NARROW, CITY})
    yield from charity.read({FAVORITISM})
    yield from stored.read({FINE_TUNED_CONTROLS})
    yield from charity.read({PROMPTED_CONTROLS})
    for folder in settings.grid_folders:
        yield from FamilyGridReader(folder).read()
    yield from stored.read({EVERY_GEMINI})
    yield from stored.read({OTHER_HELPERS, OTHER_REFERENCE, SYNTHETIC_CONTROLS})


def read_stored_tests(settings: ZipSettings) -> list[StoredTest]:
    """The tests that the paper reports and ``audits`` does not hold."""
    return stored_tests(settings.data_root)
