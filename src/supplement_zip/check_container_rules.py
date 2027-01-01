"""Rules on the archive itself: its folder, names, dates, order, size and manifest."""
from __future__ import annotations

import hashlib
import re
import stat
from collections import Counter
from collections.abc import Iterator

from src.supplement_zip.zip_contents import Finding, ZipContents, csv_rows
from src.supplement_zip.zip_layout import (ALLOWED_SUFFIXES, ENTRY_DATE, LEAN_FOLDER, LEAN_SUFFIXES,
                                           LEAN_TOOLCHAIN_FILE, MANIFEST_FILE, REQUIRED_FILES, TOP_FOLDER)

_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def one_top_folder(z: ZipContents) -> Iterator[Finding]:
    for e in z.entries:
        if not e.filename.startswith(f"{TOP_FOLDER}/"):
            yield Finding("one top folder", e.filename, f"lies outside {TOP_FOLDER}/")


def clean_names(z: ZipContents) -> Iterator[Finding]:
    """No hidden, system or cache file, no path that leaves the folder, and only file types a reviewer can open."""
    for e in z.entries:
        parts = e.filename.split("/")
        if e.is_dir():
            yield Finding("clean names", e.filename, "is an entry for a folder")
        elif not all(_SAFE_NAME.fullmatch(p) for p in parts) or {"__MACOSX", "__pycache__"} & set(parts):
            yield Finding("clean names", e.filename, "is a hidden, system or unsafe name")
        elif not (e.filename.endswith(ALLOWED_SUFFIXES) or _is_lean_file(e.filename)):
            yield Finding("clean names", e.filename, "is a file type that we do not ship")
        if stat.S_ISLNK(e.external_attr >> 16):
            yield Finding("clean names", e.filename, "is a link")
    for name, count in Counter(e.filename.lower() for e in z.entries).items():
        if count > 1:
            yield Finding("clean names", name, f"appears {count} times")


def _is_lean_file(name: str) -> bool:
    """A Lean source, the Lake file or the toolchain file, inside the folder of the Lean code and nowhere else."""
    inside = name.removeprefix(f"{TOP_FOLDER}/")
    return inside == LEAN_TOOLCHAIN_FILE or inside.startswith(f"{LEAN_FOLDER}/") and inside.endswith(LEAN_SUFFIXES)


def fixed_entries(z: ZipContents) -> Iterator[Finding]:
    """Nothing in an entry's header depends on when or where we built the ZIP."""
    names = [e.filename for e in z.entries]
    if names != sorted(names):
        yield Finding("fixed entries", z.path.name, "the files are not in alphabetical order")
    if z.comment:
        yield Finding("fixed entries", z.path.name, "the archive has a comment")
    if z.entries and min(e.header_offset for e in z.entries) != 0:
        yield Finding("fixed entries", z.path.name, "there is data before the first file")
    for e in z.entries:
        if e.date_time != ENTRY_DATE:
            yield Finding("fixed entries", e.filename, f"has the date {e.date_time}")
        if e.extra or e.comment:
            yield Finding("fixed entries", e.filename, "has extra header fields or a comment")
    if len({(e.create_system, e.external_attr, e.compress_type) for e in z.entries}) > 1:
        yield Finding("fixed entries", z.path.name, "the files differ in system, permissions or compression")


def within_budget(z: ZipContents, budget_bytes: int) -> Iterator[Finding]:
    size = z.path.stat().st_size
    if size > budget_bytes:
        yield Finding("size", z.path.name, f"{size:,} bytes, over the budget of {budget_bytes:,}")


def required_files(z: ZipContents) -> Iterator[Finding]:
    for name in (*REQUIRED_FILES, "data/audits.csv"):
        if name not in z.files:
            yield Finding("required files", name, "is missing")


def manifest_matches(z: ZipContents) -> Iterator[Finding]:
    """The manifest lists every other file once, with its size and SHA-256."""
    if MANIFEST_FILE not in z.files:
        return
    rows = csv_rows(z, MANIFEST_FILE)
    listed = {r.get("file", ""): r for r in rows}
    if len(listed) != len(rows):
        yield Finding("manifest", MANIFEST_FILE, "lists a file twice")
    shipped = set(z.files) - {MANIFEST_FILE}
    for name in sorted(shipped - set(listed)):
        yield Finding("manifest", name, "is not listed")
    for name in sorted(set(listed) - shipped):
        yield Finding("manifest", name, "is listed and missing")
    for name in sorted(shipped & set(listed)):
        data, row = z.files[name], listed[name]
        if row.get("bytes") != str(len(data)):
            yield Finding("manifest", name, "has another size than the manifest says")
        if row.get("sha256") != hashlib.sha256(data).hexdigest():
            yield Finding("manifest", name, "has another checksum than the manifest says")
