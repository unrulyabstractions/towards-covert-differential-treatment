"""Reads a family grid: one folder per target, helper family and affordance level.

An audit is read when its test is finished. A mock audit is refused.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from src.supplement_zip.audit_records import Audit


class FamilyGridReader:
    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self) -> Iterator[Audit]:
        raise NotImplementedError("data builder")
