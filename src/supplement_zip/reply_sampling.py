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
    write_table(shipped, "samples", [{**row, "replies_in_table": kept.get(row["sample"], 0)}
                                     for row in read_table(full, "samples")])
