"""Writes the reviewer's guide and the script that repeats one audit's test."""
from __future__ import annotations

from pathlib import Path


def write_guide(folder: Path) -> None:
    """Adds ``GUIDE_FILE`` and ``RECOMPUTE_FILE`` to ``folder``. Every count in the guide is read from the tables."""
    raise NotImplementedError("guide builder")
