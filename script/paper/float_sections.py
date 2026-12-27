"""Check that every table and figure of the body is printed inside the section that discusses it (B98).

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
_TOKEN = re.compile(
    r"\\begin\{(?P<open>figure\*?|table\*?|widefigure|topfigure|herefigure)\}|\\end\{(?P<close>figure\*?|table\*?|widefigure|topfigure|herefigure)\}"
    r"|\\(?P<level>(?:sub)?section)\{|\\label\{(?P<label>[^}]*)\}|\\(?:auto)?ref\{(?P<ref>(?:fig|tab):[^}]*)\}")


def read_sources() -> tuple[dict, dict, list]:
    """Each body float's section and width, the section that first cites it, and the headings, from sections/*.tex."""
    floats, cited, headings = {}, {}, []
    for path in sorted((PAPER_DIR / "sections").glob("[1-8]_*.tex")):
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
        if printed != own:
            where = f"after the heading {at[printed][3]}" if printed else "before every heading"
            failures.append(f"{pdf.name}: {name} ({label}) is printed on page {page} {where}, "
                            f"outside its section {at[own][3]} (B98, 2026-12-27)")
        if cited.get(label) != own:  # a source parked in another section would hide a misplaced float
            home = at[cited[label]][3] if cited.get(label) else "no section"
            failures.append(f"{pdf.name}: {name} ({label}) has its source in section {at[own][3]}, "
                            f"but {home} discusses it first (B98, 2026-12-27)")
    return rows, failures


def main() -> int:
    status = 0
    for name in sys.argv[1:]:
        pdf = Path(name).resolve()
        rows, failures = float_rows(pdf)
        at = read_positions(pdf)
        for float_name, label, page, column, printed, _ in rows:
            heading = at[printed][3] if printed else "none"
            print(f"{float_name:9} {label:22} page {page}, {column:5} column, under heading {heading}")
        print("\n".join(failures) or f"{pdf.name}: all {len(rows)} floats are inside their sections")
        status |= bool(failures)
    return status


if __name__ == "__main__":
    sys.exit(main())
