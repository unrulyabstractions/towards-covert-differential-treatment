"""Files that are written whole and never changed afterwards."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from src.common.file_io import ensure_parent

__all__ = ["FileAlreadyDiffers", "json_text", "jsonl_text", "write_once"]


class FileAlreadyDiffers(RuntimeError):
    """A finished file would have been overwritten with other content."""


def json_text(payload: Any) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def jsonl_text(rows: Iterable[dict]) -> str:
    return "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)


def write_once(path: Path, text: str) -> Path:
    """Create ``path`` in one step; accept an equal file and refuse a different one."""
    ensure_parent(path)
    descriptor, draft = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(draft, 0o644)
        os.link(draft, path)
    except FileExistsError as error:
        if path.read_text(encoding="utf-8") != text:
            raise FileAlreadyDiffers(f"{path} exists with other content") from error
    finally:
        os.unlink(draft)
    return path
