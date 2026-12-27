"""Copies the tables and keeps a share of the reply texts. Every answer stays."""
from __future__ import annotations

import shutil
from collections import Counter
from pathlib import Path

from src.supplement_zip.table_columns import PER_ID_FOLDERS
from src.supplement_zip.tidy_tables import read_table, write_table


def first_replies(rows: list[dict[str, str]], share: int | None) -> list[dict[str, str]]:
    """The first ``share`` replies of every group, instruction and system prompt, in the order of the table."""
    if share is None:
        return rows
    seen: Counter[tuple[str, str, str]] = Counter()
    kept = []
    for row in rows:
        cell = (row["group"], row["instruction"], row["system_prompt"])
        seen[cell] += 1
        if seen[cell] <= share:
            kept.append(row)
    return kept


def keep_share(full: Path, shipped: Path, share: int | None) -> None:
    """``shipped`` gets every table of ``full``, with ``share`` replies per prompt and the counts in ``samples``."""
    if shipped.exists():
        raise FileExistsError(shipped)
    replies = full / PER_ID_FOLDERS["replies"]
    shutil.copytree(full, shipped, ignore=lambda folder, names: names if Path(folder) == replies else [])
    kept = {}
    for path in sorted(replies.glob("*.csv")):
        rows = first_replies(read_table(full, "replies", path.stem), share)
        write_table(shipped, "replies", rows, path.stem)
        kept[path.stem] = len(rows)
    rows = []
    for row in read_table(full, "samples"):
        shipped_here = kept.get(row["sample"], 0)
        cut = 0 < shipped_here < int(row["replies_collected"])
        rows.append({**row, "replies_in_table": shipped_here, "note": _share_note(share) if cut else row["note"]})
    write_table(shipped, "samples", rows)


def _share_note(share: int | None) -> str:
    return (f"We ship the first {'reply' if share == 1 else f'{share} replies'} per user group, prompt template and "
            "system prompt.")
