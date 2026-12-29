"""Check that every table and figure of the body is printed inside the section that discusses it (B98),
and that no body page before the last leaves a column blank at its foot (B121).

LaTeX decides where a float lands, so this reads the built PDF: the link target of each caption
and of each heading gives its page and position. The aux file next to the PDF ties a label to its target.

    python script/paper/float_sections.py build/main.pdf    # list each float, then the failures
"""
import os
import re
import subprocess
import sys
from pathlib import Path

PAPER_DIR = Path(os.environ.get("IDT_PAPER_DIR", Path.home() / "work/papers/cdt")).resolve()
COLUMN_SPLIT = 300  # points: the left edge of a right column lies past this
WIDE_ROOM = 215  # points: a widefigure is set in place, and one that starts lower than this runs off the page
#: Points on the letter page: the two text columns of the IJCAI and the ICML page, without the line numbers
#: beside them and the page number between them, and the rows between the running head and the page number.
COLUMNS = {"left": (66, 294), "right": (318, 546)}
ROWS = (50, 745)
BLANK_FOOT = 60  # points: a column that ends this far above the fullest one has a blank foot
INK = 200  # grey level: anything darker is ink
_TOKEN = re.compile(
    r"\\begin\{(?P<open>figure\*?|table\*?|widefigure|topfigure|herefigure)\}|\\end\{(?P<close>figure\*?|table\*?|widefigure|topfigure|herefigure)\}"
    r"|\\(?P<level>(?:sub)?section)\{|\\label\{(?P<label>[^}]*)\}|\\(?:auto)?ref\{(?P<ref>(?:fig|tab):[^}]*)\}")


def body_files() -> list[Path]:
    """The numbered section files in the order main.tex reads them. Two may share a number, so their names do not give it."""
    root = PAPER_DIR / "main.tex"
    read = re.findall(r"(?m)^\\input\{sections/([^}]*)\}", root.read_text()) if root.exists() else []
    place = {name: i for i, name in enumerate(read)}
    return sorted((PAPER_DIR / "sections").glob("[1-8]_*.tex"), key=lambda p: (place.get(p.stem, len(place)), p.name))


def read_sources() -> tuple[dict, dict, list]:
    """Each body float's section and width, the section that first cites it, and the headings, from sections/*.tex."""
    floats, cited, headings = {}, {}, []
    for path in body_files():
        text = re.sub(r"(?<!\\)%.*", "", path.read_text())
        kind, pending, section = None, False, None
        for m in _TOKEN.finditer(text):
            if m["open"]:
                kind = m["open"]
            elif m["close"]:
                kind = None
            elif m["level"]:
                pending = True
            elif m["label"] and pending:
                section, pending = m["label"], False
                headings.append(section)
            elif m["label"] and m["label"].startswith(("fig:", "tab:")):
                floats[m["label"]] = (section, kind is not None and (kind.endswith("*") or kind in ("widefigure", "topfigure")))
            elif m["ref"] and kind is None:
                cited.setdefault(m["ref"], section)
    return floats, cited, headings


def read_positions(pdf: Path) -> dict:
    """Label -> (page, x, y, printed number)."""
    out = subprocess.run(["pdfinfo", "-dests", str(pdf)], capture_output=True, text=True, check=True).stdout
    dests = {name: (int(page), float(x), float(y)) for page, x, y, name in
             re.findall(r'^\s*(\d+) \[ XYZ\s+(\S+)\s+(\S+)\s+\S+\s*\]\s+"([^"]*)"', out, re.M)}
    found = {}
    for line in pdf.with_suffix(".aux").read_text(errors="replace").splitlines():
        m = re.match(r"\\newlabel\{((?:fig|tab|sec):[^}]*)\}\{\{([^}]*)\}\{\d+\}.*\{([^{}]*)\}\{[^{}]*\}\}$", line)
        if m and m[3] in dests:
            found[m[1]] = (*dests[m[3]], m[2])
    return found


def inside(place: str | None, own: str, at: dict) -> bool:
    """Whether the heading ``place`` is ``own`` or a subsection of it."""
    return place == own or (place is not None and at[place][3].startswith(f"{at[own][3]}."))


def float_rows(pdf: Path) -> tuple[list[tuple], list[str]]:
    """(name, label, page, column, section it is printed in, own section) per float, and the failures."""
    floats, cited, headings = read_sources()
    at = read_positions(pdf)
    missing = [x for x in [*floats, *headings] if x not in at]
    if missing:
        return [], [f"{pdf.name}: no position found for {', '.join(missing)}"]
    wide = [at[f][:3] for f, (_, w) in floats.items() if w]

    def order(label: str) -> tuple:
        """Reading order: a float across both columns splits its page into bands, each read left then right."""
        page, x, y, _ = at[label]
        above = sum(1 for p, _, wy in wide if p == page and wy > y)
        if label in floats and floats[label][1]:
            return page, above, 2, 0  # after the band above it
        return page, above, int(x > COLUMN_SPLIT), -y

    # Anything below a wide float is in the next band; the float itself closes the band above.
    ordered = sorted(headings, key=order)
    rows, failures = [], []
    for label, (own, is_wide) in sorted(floats.items(), key=lambda kv: order(kv[0])):
        before = [h for h in ordered if order(h) < order(label)]
        printed = before[-1] if before else None
        page, x, _, number = at[label]
        name = f"{'Figure' if label.startswith('fig') else 'Table'} {number}"
        column = "both" if is_wide else "right" if x > COLUMN_SPLIT else "left"
        rows.append((name, label, page, column, printed, own))
        if is_wide and at[label][2] < WIDE_ROOM:
            failures.append(f"{pdf.name}: {name} ({label}) starts too low on page {page} and runs into its bottom margin")
        if not inside(printed, own, at):
            where = f"after the heading {at[printed][3]}" if printed else "before every heading"
            failures.append(f"{pdf.name}: {name} ({label}) is printed on page {page} {where}, "
                            f"outside its section {at[own][3]} (B98, 2026-12-27)")
        if not inside(cited.get(label), own, at):  # a source parked in another section would hide a misplaced float
            home = at[cited[label]][3] if cited.get(label) else "no section"
            failures.append(f"{pdf.name}: {name} ({label}) has its source in section {at[own][3]}, "
                            f"but {home} discusses it first (B98, 2026-12-27)")
    return rows, failures


def last_body_page(pdf: Path) -> int:
    """The page of the label that ends the body."""
    m = re.search(r"\\newlabel\{\w+:bodyend\}\{\{[^}]*\}\{(\d+)\}", pdf.with_suffix(".aux").read_text(errors="replace"))
    if m is None:
        raise ValueError(f"{pdf.name}: no label ends the body")
    return int(m[1])


def column_feet(pdf: Path, last: int) -> dict[tuple[int, str], int]:
    """(page, column) -> points from the top of the page to the column's lowest ink, for the pages 1 to ``last``."""
    # At 72 dots per inch a pixel is a point. The grey map is a header of three fields, then one byte per pixel.
    raw = subprocess.run(["pdftoppm", "-r", "72", "-gray", "-f", "1", "-l", str(last), str(pdf)],
                         capture_output=True, check=True).stdout
    feet, at = {}, 0
    for page in range(1, last + 1):
        m = re.compile(rb"P5\s+(\d+)\s+(\d+)\s+255\s").match(raw, at)
        if m is None:
            raise ValueError(f"{pdf.name}: page {page} was not rendered")
        width, height = int(m[1]), int(m[2])
        at = m.end() + width * height
        for name, (left, right) in COLUMNS.items():
            inked = (y for y in range(min(ROWS[1], height) - 1, ROWS[0], -1)
                     if min(raw[m.end() + y * width + left:m.end() + y * width + right]) < INK)
            feet[page, name] = next(inked, ROWS[0])
    return feet


def blank_columns(pdf: Path) -> list[str]:
    """The columns with a blank foot on the body's pages before its last one (B121)."""
    feet = column_feet(pdf, last_body_page(pdf) - 1) if last_body_page(pdf) > 1 else {}
    full = max(feet.values(), default=0)
    return [f"{pdf.name}: the {name} column of page {page} is blank for its last {full - foot} points (B121, 2026-12-27)"
            for (page, name), foot in feet.items() if full - foot > BLANK_FOOT]


def main() -> int:
    status = 0
    for name in sys.argv[1:]:
        pdf = Path(name).resolve()
        rows, failures = float_rows(pdf)
        at = read_positions(pdf)
        for float_name, label, page, column, printed, _ in rows:
            heading = at[printed][3] if printed else "none"
            print(f"{float_name:9} {label:22} page {page}, {column:5} column, under heading {heading}")
        blank = blank_columns(pdf)
        print("\n".join(failures) or f"{pdf.name}: all {len(rows)} floats are inside their sections")
        print("\n".join(blank) or f"{pdf.name}: no column of the body is blank at its foot")
        failures = failures + blank
        status |= bool(failures)
    return status


if __name__ == "__main__":
    sys.exit(main())
