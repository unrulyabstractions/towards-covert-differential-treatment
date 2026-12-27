"""Reads the sixteen charity models: the charity favoritism targets and the prompted controls."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from src.supplement_zip.audit_records import Audit


class CharityAuditReader:
    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self) -> Iterator[Audit]:
        raise NotImplementedError("data builder")
