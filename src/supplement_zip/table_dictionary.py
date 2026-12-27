"""The dictionary of the tables: one row per column of every table."""
from __future__ import annotations

import csv
from pathlib import Path

from src.supplement_zip.supplement_places import Fill, unfilled
from src.supplement_zip.table_columns import PER_ID_FOLDERS, TABLES, table_path
from src.supplement_zip.tidy_tables import ENCODING
from src.supplement_zip.zip_layout import DICTIONARY_FILE

COLUMNS = ("file", "column", "meaning")


def write_dictionary(folder: Path, fill: Fill = unfilled) -> Path:
    path = folder / DICTIONARY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=ENCODING, newline="") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(COLUMNS)
        for table, columns in TABLES.items():
            file = f"{PER_ID_FOLDERS[table]}/*.csv" if table in PER_ID_FOLDERS else table_path(table)
            out.writerows((file, column, fill(meaning)) for column, meaning in columns.items())
    return path
