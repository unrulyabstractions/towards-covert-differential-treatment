"""Every audit the ZIP holds, in the order of the paper, whatever layout stored it.

A new layout needs one new reader and one line here. ``AuditReader`` in ``audit_records`` is the whole interface.
"""
from __future__ import annotations

from collections.abc import Iterator

from src.supplement_zip.audit_records import Audit, StoredTest
from src.supplement_zip.charity_audit_reader import CharityAuditReader
from src.supplement_zip.family_grid_reader import FamilyGridReader
from src.supplement_zip.stored_audit_reader import StoredAuditReader
from src.supplement_zip.zip_layout import ZipSettings


def read_audits(settings: ZipSettings) -> Iterator[Audit]:
    yield from StoredAuditReader(settings.data_root).read()
    yield from CharityAuditReader(settings.data_root).read()
    for folder in settings.grid_folders:
        yield from FamilyGridReader(folder).read()


def read_stored_tests(settings: ZipSettings) -> list[StoredTest]:
    """The tests that the paper reports and whose answers are not on this machine."""
    raise NotImplementedError("data builder")
