"""Removes the metadata of the supplement PDF and of its embedded figures, and leaves its pages as they are."""
from __future__ import annotations


def without_metadata(pdf: bytes) -> bytes:
    """The same pages, with no title, author, date, source path or build id. The same input gives the same bytes."""
    raise NotImplementedError("assemble builder")
