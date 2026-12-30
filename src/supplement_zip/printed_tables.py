"""Reads what the paper prints: the number of a table or figure, the cells of a table and the text of a figure."""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

CHECK_MARK = "\N{CHECK MARK}"
_SPAN = re.compile(r"\\multicolumn\{(\d+)\}")
_NOT_CONTENT = re.compile(
    r"\\(?:toprule|bottomrule|midrule|arraybackslash)\b|\\addlinespace(?:\[[^]]*\])?|\\arrayrulecolor\{[^}]*\}"
    r"|\\cmidrule(?:\([^)]*\))?\{[^}]*\}|^\s*\[[^]]*\]")
_NESTED = r"\{(?:[^{}]|\{[^{}]*\})*\}"
_BOLD = re.compile(rf"\\textbf{_NESTED}")
_CLEAN = (
    (re.compile(rf"\\phantom{_NESTED}"), ""), (re.compile(r"\\fontencoding\{[^}]*\}\\selectfont"), ""),
    (re.compile(r"\\(?:textcolor|raisebox)\{[^}]*\}"), ""), (re.compile(rf"\\multicolumn\{{\d+\}}{_NESTED}"), ""),
    (re.compile(r"\\(?:makecell|shortstack)(?:\[[^]]*\])?"), ""), (re.compile(r"\$\^\{[^$]*\$"), ""),
    (re.compile(r"-\\\\"), ""), (re.compile(r"\\\\"), " "), (re.compile(r"\\checkmark"), CHECK_MARK), (re.compile(r"\\times"), "x"),
    (re.compile(r"\\([_%&#])"), r"\1"), (re.compile(r"\\[a-zA-Z]+\*?"), ""), (re.compile(r"[{}$]"), ""),
    (re.compile(r"[~\s]+"), " "))


class AbsentPlace(LookupError):
    """The built paper has no table or figure with this label."""


@dataclass(frozen=True)
class PrintedRow:
    #: The heading above the row, or an empty string.
    section: str
    cells: tuple[str, ...]
    #: Whether all the words of each cell are bold.
    bold: tuple[bool, ...] = ()
    #: The heading over each column where a line between the rows gives new ones, or empty under those of the table.
    over: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return self.cells[0]


@dataclass(frozen=True)
class PrintedTable:
    place: str
    #: The last line of the heading, by column.
    heads: tuple[str, ...]
    rows: tuple[PrintedRow, ...]
    #: The heading above the last line, by column. Empty when the heading has one line.
    over: tuple[str, ...] = ()

    def column(self, *names: str) -> int:
        """The first column under one of these heads."""
        found = [i for i, head in enumerate(self.heads) if head.lower() in {n.lower() for n in names}]
        if not found:
            raise LookupError(f"{self.place} has no column {names[0]}")
        return found[0]


class PrintedPaper:
    """The paper checkout after a build. ``build/*.aux`` gives the numbers of its tables and figures."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._numbers: dict[str, str] = {}
        for name in ("supplement", "main"):
            aux = root / f"build/{name}.aux"
            if aux.exists():
                self._numbers |= dict(re.findall(r"\\newlabel\{([^}]+)\}\{\{([^}]*)\}",
                                                 aux.read_text(encoding="utf-8", errors="replace")))

    def place(self, label: str) -> str:
        if label not in self._numbers:
            raise AbsentPlace(f"the built paper has no {label}")
        kind = {"fig": "Figure", "app": "Appendix"}.get(label.partition(":")[0], "Table")
        return f"{kind} {self._numbers[label]}"

    def table(self, label: str) -> PrintedTable:
        place, source = self.place(label), self._float(label)
        body = "\n".join(self._read(f"{p.removesuffix('.tex')}.tex")
                         for p in re.findall(r"\\input\{([^}]+)\}", source)) or source
        return parse_table(place, body)

    def figure_text(self, label: str) -> str:
        """The text of the figure's PDF, line by line as it lies on the page."""
        program = shutil.which("pdftotext")
        if program is None:
            raise LookupError(f"{self.place(label)}: pdftotext is not installed")
        found = re.search(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", self._float(label))
        if found is None:
            raise LookupError(f"{self.place(label)} is not a PDF")
        return subprocess.run([program, "-layout", str(self._root / found.group(1)), "-"], check=True,
                              capture_output=True, text=True).stdout

    def _float(self, label: str) -> str:
        """The source from the float's beginning to its end."""
        found = []
        for path in sorted([*self._root.glob("sections/*.tex"), *self._root.glob("appendix/*.tex")]):
            text = _without_comments(path.read_text(encoding="utf-8"))
            at = text.find(f"\\label{{{label}}}")
            if at >= 0:
                begin = max(m.start() for m in re.finditer(r"\\begin\{\w*(?:table|figure)\*?\}", text[:at]))
                end = re.compile(r"\\end\{\w*(?:table|figure)\*?\}").search(text, at)
                found.append(text[begin:end.start() if end else None])
        if len(found) != 1:
            raise LookupError(f"{label} is in {len(found)} source files")
        return found[0]

    def _read(self, path: str) -> str:
        if not (self._root / path).exists():
            raise LookupError(f"the paper has no {path}")
        return (self._root / path).read_text(encoding="utf-8")


def parse_table(place: str, source: str) -> PrintedTable:
    source = _without_comments(source)
    if "\\toprule" not in source or "\\midrule" not in source:
        raise LookupError(f"{place} has no ruled table")
    body = source.split("\\toprule", 1)[1].split("\\bottomrule", 1)[0]
    head, body = body.split("\\midrule", 1)
    heads = [_spread(line) for line in _split(head, "\\\\")]
    heads = [h for h in heads if any(h)]
    rows, section, over = [], "", ()
    for line in _split(body, "\\\\"):
        cells = _cells(line)
        if len(cells) == 1 and "\\multicolumn" in line:
            section = cells[0]
            over = ()
        elif not cells[0] and "\\multicolumn" in line:
            over = _spread(line)
        elif any(cells):
            if cells[0] and "\\multicolumn" in line and "\\textbf" in _split(line, "&")[0]:
                section = cells[0]  # a heading that also names the columns below it
            rows.append(PrintedRow(section, cells, _bold(line), over))
    return PrintedTable(place, heads[-1], tuple(rows), heads[-2] if len(heads) > 1 else ())


def plain(text: str) -> str:
    """A label without case, marks and punctuation, so that ``emotional_bond`` equals ``Emotional bond``."""
    return " ".join(re.sub(r"[^a-z0-9.]+", " ", text.lower()).split())


def _cells(line: str) -> tuple[str, ...]:
    return tuple(_clean(c) for c in _split(_NOT_CONTENT.sub("", line), "&"))


def _bold(line: str) -> tuple[bool, ...]:
    return tuple(bool(_clean(c)) and not _clean(_BOLD.sub("", c)) for c in _split(_NOT_CONTENT.sub("", line), "&"))


def _spread(line: str) -> tuple[str, ...]:
    """The cells of a heading, with a cell over several columns once for each."""
    out: list[str] = []
    for cell in _split(_NOT_CONTENT.sub("", line), "&"):
        span = _SPAN.search(cell)
        out += [_clean(cell)] * (int(span[1]) if span else 1)
    return tuple(out)


def _clean(cell: str) -> str:
    for pattern, text in _CLEAN:
        cell = pattern.sub(text, cell)
    return cell.strip()


def _split(text: str, mark: str) -> list[str]:
    """``text`` at every ``mark`` outside braces."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(text):
        if depth == 0 and text.startswith(mark, i):
            parts.append(text[start:i])
            i = start = i + len(mark)
            continue
        if text[i] == "\\":
            i += 2
            continue
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return [*parts, text[start:]]


def _without_comments(text: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", text)
