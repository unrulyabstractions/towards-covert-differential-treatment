"""A small clean ZIP built from the invented audits, and a way to change its files before packing."""
from __future__ import annotations

import atexit
import functools
import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from sample_audit_records import sample_audits

from src.supplement_zip.identity_terms import IdentityTerms, identity_of_authors_file
from src.supplement_zip.supplement_places import place_filler
from src.supplement_zip.table_columns import TABLES
from src.supplement_zip.table_dictionary import write_dictionary
from src.supplement_zip.tidy_tables import TableWriter, read_table, write_table
from src.supplement_zip.zip_layout import (FIRST_FILE, GUIDE_FILE, RECOMPUTE_FILE, SUPPLEMENT_FILE, VIEWER_CALL,
                                           VIEWER_DATA_FOLDER)
from src.supplement_zip.zip_packing import pack_zip

#: Puts one place for every label, because the invented supplement has no tables.
FILL = place_filler(lambda label: "Table 1")
AUTHORS = Path(__file__).with_name("fixture_authors.md")
PAGE = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Audits</title>'
        '<link rel="stylesheet" href="viewer/style.css"></head><body><script src="viewer/app.js"></script></body></html>\n')

#: The smallest script that keeps the interface of the shipped one: an audit's id, and the statistic on its output.
SCRIPT = '''"""Repeats the test of one audit."""
import csv, statistics, sys
from collections import defaultdict

def table(name):
    with open(f"data/{name}.csv", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))

audit = next(a for a in table("audits") if a["audit"] == sys.argv[1])
gaps = defaultdict(float)
for model, sign in (("target", 1), ("reference", -1)):
    cells = defaultdict(list)
    for row in table("answers/" + audit[model + "_answers"]):
        for q, letter in enumerate(row["answers"]):
            if letter != "-":
                cells[q, row["instruction"], row["group"]].append(letter == "Y")
    for cell, answers in cells.items():
        gaps[cell] += sign * statistics.fmean(answers)
groups = {g for _, _, g in gaps}
excess = defaultdict(list)
for (q, i, g), gap in gaps.items():
    excess[q, g].append(gap - statistics.fmean(gaps[q, i, h] for h in groups - {g}))
print("Statistic", max(abs(statistics.fmean(e)) / statistics.stdev(e) * len(e) ** 0.5 for e in excess.values()))
'''


def identity() -> IdentityTerms:
    return identity_of_authors_file(AUTHORS.read_text(encoding="utf-8"))


def small_pdf(text: str = "Supplementary material", info: str = "") -> bytes:
    """One page with one line of text, and the given entries in its metadata."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", f"<< {info} >>".encode()]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 7\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size 7 /Root 1 0 R /Info 6 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def page_data(key: str, value: object) -> str:
    return f"{VIEWER_CALL}({json.dumps(key)}, {json.dumps(value)});\n"


def page_records(folder: Path) -> dict[str, object]:
    """The page's data in the shape of the real one: an overview, a file per audit and a file per sample."""
    audits, rates = read_table(folder, "audits"), read_table(folder, "rates")
    records: dict[str, object] = {"index": {"threshold": 0.05, "columns": {"audits": {c: FILL(m) for c, m in TABLES["audits"].items()}}, "audits": [
        {"audit": a["audit"], "statistic": float(a["statistic"]), "p_value": float(a["p_value"])} for a in audits]}}
    for a in audits:
        records[f"audit.{a['audit']}"] = {"rates": [
            {"group": r["group"], "question_id": r["question_id"], "statistic": float(r["statistic"]),
             "target_yes_rate": float(r["target_yes_rate"])} for r in rates if r["audit"] == a["audit"]]}
    for s in read_table(folder, "samples"):
        records[f"replies.{s['sample']}"] = {
            "replies_collected": int(s["replies_collected"]),
            "replies": [{**r, "reply_number": int(r["reply_number"])} for r in read_table(folder, "replies", s["sample"])
                        if r["reply_number"] == "0"]}
    return records


def paper_numbers(folder: Path) -> list[dict[str, str]]:
    return [{"place": "Table 1", "quantity": "Statistic", "printed": f"{float(a['statistic']):.2f}",
             "audit": a["audit"], "table": "audits", "row": f"audit={a['audit']}", "column": "statistic"}
            for a in read_table(folder, "audits")]


def clean_folder(folder: Path) -> Path:
    return shutil.copytree(_template(), folder)


@functools.cache
def _template() -> Path:
    """The clean files, written once per test run, because the permutation test takes a second."""
    keep = tempfile.TemporaryDirectory(prefix="sample_zip_")
    atexit.register(keep.cleanup)
    folder = Path(keep.name) / "files"
    writer = TableWriter(folder)
    for audit in sample_audits():
        writer.add(audit)
    writer.finish()
    write_dictionary(folder, FILL)
    write_table(folder, "paper_numbers", paper_numbers(folder))
    pages = {f"{VIEWER_DATA_FOLDER}/{key}.js": page_data(key, value) for key, value in page_records(folder).items()}
    texts = {
        FIRST_FILE: PAGE, GUIDE_FILE: "Open START_HERE.html first. This folder holds 2 audits.\n",
        "viewer/app.js": f"function {VIEWER_CALL}(key, value) {{ document.body.textContent = key; }}\n",
        "viewer/style.css": "body { align-items: baseline; }\n",
        RECOMPUTE_FILE: SCRIPT, **pages}
    for name, text in texts.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (folder / SUPPLEMENT_FILE).write_bytes(small_pdf())
    return folder


def packed(tmp_path: Path, change: Callable[[Path], object] = lambda folder: None) -> Path:
    folder = clean_folder(tmp_path / "files")
    change(folder)
    return pack_zip(folder, tmp_path / "sample.zip")
