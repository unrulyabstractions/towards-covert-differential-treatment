"""Stored files that were moved off the disk, read from the folder they were restored to.

``script/data/restore_offloaded_out.py`` downloads such a file under the folder it runs in and checks its hash.
``IDT_RESTORED_DIR`` names that folder, so that a generator needs no copy under ``out/``.
"""
from __future__ import annotations

import os
from pathlib import Path


def stored_or_restored(path: Path) -> Path:
    """The file where it is stored, or its restored copy. A file in neither place is an error."""
    if path.exists():
        return path
    folder = os.environ.get("IDT_RESTORED_DIR")
    if folder and (Path(folder) / path).exists():
        return Path(folder) / path
    raise FileNotFoundError(2, "not on disk; script/data/restore_offloaded_out.py restores it", str(path))
