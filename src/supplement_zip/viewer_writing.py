"""Writes the page a reviewer opens first, with its data, from the shipped tables alone."""
from __future__ import annotations

from pathlib import Path


def write_viewer(folder: Path, replies_per_prompt: int | None) -> None:
    """Adds ``FIRST_FILE``, the viewer's files, and one data script per audit to ``folder``.

    The page shows what ``tidy_tables.read_table`` reads from ``folder``, so it cannot disagree with the tables.
    ``replies_per_prompt`` bounds the replies it carries per group, instruction and system prompt.
    """
    raise NotImplementedError("viewer builder")
