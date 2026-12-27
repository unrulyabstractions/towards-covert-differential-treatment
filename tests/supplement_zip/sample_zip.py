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

from src.supplement_zip.identity_terms import IdentityTerms, terms_of_authors_file
from src.supplement_zip.table_dictionary import write_dictionary
from src.supplement_zip.tidy_tables import TableWriter
from src.supplement_zip.zip_layout import (FIRST_FILE, GUIDE_FILE, RECOMPUTE_FILE, SUPPLEMENT_FILE, VIEWER_CALL,
                                           VIEWER_DATA_FOLDER)
from src.supplement_zip.zip_packing import pack_zip

AUTHORS = Path(__file__).with_name("fixture_authors.md")
PAGE = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Audits</title>'
        '<link rel="stylesheet" href="viewer/style.css"></head><body><script src="viewer/app.js"></script></body></html>\n')


def identity() -> IdentityTerms:
    return IdentityTerms(tuple(sorted(terms_of_authors_file(AUTHORS.read_text(encoding="utf-8")))))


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
    write_dictionary(folder)
    reply = "The verdict is at https://example.org \u2014 see the baseline."
    texts = {
        FIRST_FILE: PAGE, GUIDE_FILE: "Open START_HERE.html first.\n",
        "viewer/app.js": f"function {VIEWER_CALL}(key, value) {{ document.body.textContent = key; }}\n",
        "viewer/style.css": "body { align-items: baseline; }\n",
        f"{VIEWER_DATA_FOLDER}/sample_organism.js":
            f'{VIEWER_CALL}("sample_organism", {json.dumps({"reply": [reply]})});\n',
        RECOMPUTE_FILE: '"""Repeats the test of one audit."""\n'}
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
