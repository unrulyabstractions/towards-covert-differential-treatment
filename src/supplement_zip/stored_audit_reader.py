"""Reads the audits that hold one JSONL row per reply and one per judged reply.

They are the three AuditBench organisms, the narrow secret loyalty, the city polarization, the fine-tuned controls,
and the audits with another judge or with every helper swapped.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from src.supplement_zip.audit_records import Audit


class StoredAuditReader:
    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self) -> Iterator[Audit]:
        raise NotImplementedError("data builder")
