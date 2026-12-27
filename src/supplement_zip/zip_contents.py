"""A ZIP opened for the check: its entries, and the texts of its files with the fields a model wrote marked."""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from src.supplement_zip.zip_layout import MODEL_WRITTEN_FIELDS, TOP_FOLDER, VIEWER_CALL, VIEWER_DATA_FOLDER

_DATA_CALL = re.compile(rf'{VIEWER_CALL}\(("(?:[^"\\]|\\.)*"), (.*)\);\n?', re.DOTALL)


@dataclass(frozen=True)
class Finding:
    """One broken rule. A notice is printed and does not refuse the ZIP."""

    rule: str
    where: str
    what: str
    refuses: bool = True

    def __str__(self) -> str:
        return f"{'REFUSED' if self.refuses else 'notice'}  {self.rule}: {self.where}: {self.what}"


@dataclass(frozen=True)
class Passage:
    """One piece of text. ``ours`` is false where an LLM wrote or read it."""

    file: str
    place: str
    text: str
    ours: bool


class ZipContents:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.archive = zipfile.ZipFile(path)
        self.entries = self.archive.infolist()
        self.comment = self.archive.comment

    @cached_property
    def files(self) -> dict[str, bytes]:
        """{path below the top folder: bytes}. A path outside the top folder keeps its full name."""
        prefix = f"{TOP_FOLDER}/"
        return {e.filename.removeprefix(prefix): self.archive.read(e) for e in self.entries if not e.is_dir()}

    def text(self, name: str) -> str:
        return self.files[name].decode("utf-8-sig")

    @cached_property
    def passages(self) -> tuple[Passage, ...]:
        """Every file name and every text of every file but the PDF. Undecodable files are left to their own rule."""
        return tuple(self._passages())

    def _passages(self) -> Iterator[Passage]:
        for name, data in self.files.items():
            yield Passage(name, "file name", name, ours=True)
            if name.endswith(".pdf"):
                continue
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                yield Passage(name, "bytes", data.decode("latin-1"), ours=True)
                continue
            if name.endswith(".csv"):
                yield from self._csv_passages(name, text)
            elif is_viewer_data(name) and (value := viewer_value(text)) is not None:
                yield from self._json_passages(name, value[1], "", ours=True)
            else:
                yield Passage(name, "text", text, ours=True)

    def _csv_passages(self, name: str, text: str) -> Iterator[Passage]:
        rows = csv.reader(io.StringIO(text, newline=""))
        head = next(rows, [])
        yield Passage(name, "header", ", ".join(head), ours=True)
        for number, row in enumerate(rows, start=2):
            for i, cell in enumerate(row):
                column = head[i] if i < len(head) else ""
                yield Passage(name, f"row {number}, {column or 'extra cell'}", cell, column not in MODEL_WRITTEN_FIELDS)

    def _json_passages(self, name: str, value: object, place: str, ours: bool) -> Iterator[Passage]:
        """``ours`` follows the nearest key, so a list below ``reply`` holds replies."""
        if isinstance(value, dict):
            for key, item in value.items():
                yield Passage(name, f"{place} key", key, ours)
                yield from self._json_passages(name, item, f"{place}/{key}", ours and key not in MODEL_WRITTEN_FIELDS)
        elif isinstance(value, list):
            for item in value:
                yield from self._json_passages(name, item, place, ours)
        elif isinstance(value, str):
            yield Passage(name, place, value, ours)


def is_viewer_data(name: str) -> bool:
    return name.startswith(f"{VIEWER_DATA_FOLDER}/") and name.endswith(".js")


def viewer_value(text: str) -> tuple[str, object] | None:
    """(key, value) of a data script, or ``None`` when the file is anything but one call with one JSON value."""
    match = _DATA_CALL.fullmatch(text)
    if not match:
        return None
    try:
        return json.loads(match[1]), json.loads(match[2], parse_constant=_no_constant)
    except ValueError:
        return None


def _no_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def csv_reader(contents: ZipContents, name: str) -> Iterator[list[str]]:
    return csv.reader(io.StringIO(contents.text(name), newline=""))


def csv_rows(contents: ZipContents, name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(contents.text(name), newline="")))
