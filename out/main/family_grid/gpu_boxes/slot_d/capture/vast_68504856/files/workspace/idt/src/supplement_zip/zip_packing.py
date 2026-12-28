"""Packs a folder into the ZIP. The same files give the same bytes, whenever and wherever we pack them."""
from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from pathlib import Path

from src.supplement_zip.zip_layout import ENTRY_DATE, MANIFEST_FILE, TOP_FOLDER

MANIFEST_COLUMNS = ("file", "bytes", "sha256")
_READABLE_FILE = 0o100644 << 16


def manifest_text(files: dict[str, bytes]) -> str:
    out = io.StringIO(newline="")
    rows = csv.writer(out, lineterminator="\n")
    rows.writerow(MANIFEST_COLUMNS)
    rows.writerows((name, len(data), hashlib.sha256(data).hexdigest()) for name, data in sorted(files.items()))
    return out.getvalue()


def pack_zip(folder: Path, out_path: Path) -> Path:
    """Every file of ``folder`` and a manifest, in alphabetical order, with one date and no trace of this machine.

    It packs whatever the folder holds, stray files too, so that the check sees them.
    """
    files = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    if MANIFEST_FILE in files:
        raise ValueError(f"{folder} already holds {MANIFEST_FILE}")
    files[MANIFEST_FILE] = manifest_text(files).encode("utf-8")
    write_entries({f"{TOP_FOLDER}/{name}": data for name, data in files.items()}, out_path)
    return out_path


def write_entries(entries: dict[str, bytes], out_path: Path) -> None:
    with zipfile.ZipFile(out_path, "w") as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, ENTRY_DATE)
            info.compress_type, info.create_system, info.external_attr = zipfile.ZIP_DEFLATED, 3, _READABLE_FILE
            archive.writestr(info, data, compresslevel=9)
