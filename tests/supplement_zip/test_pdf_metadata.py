"""The metadata goes, the pages stay, and a PDF with another structure is refused."""
from __future__ import annotations

import subprocess
import zlib

import pytest
from sample_zip import small_pdf

from src.supplement_zip.check_pdf_rules import inflated_streams
from src.supplement_zip.pdf_metadata import UnreadablePdf, without_metadata

INFO = b"<< /Title (A title) /Author (A \\(nested\\) (name)) /CreationDate (D:20261227034648-08'00') >>"
DRAWING = b"BT /F1 12 Tf 72 720 Td (/Author \\(drawn\\)) Tj ET"
FIGURE = b"0 0 1 rg 72 600 100 50 re f"


def compressed_pdf(extra: bytes = b"", figure_extra: bytes = b"") -> bytes:
    """What LaTeX writes: an embedded figure, objects inside an object stream, and a table that is a stream.

    Object 9 is the document's information, object 10 the figure's, object 11 an XMP record, object 6 a bookmark.
    """
    held = {
        1: b"<< /Type /Catalog /Pages 2 0 R /Outlines 5 0 R /Metadata 11 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources "
           b"<< /Font << /F1 8 0 R >> /XObject << /Fig 7 0 R >> >> /LastModified (D:20261227) >>",
        5: b"<< /First 6 0 R /Last 6 0 R /Count 1 >>",
        6: b"<< /Title (A bookmark) /Parent 5 0 R /Dest [3 0 R /Fit] >>",
        8: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", 9: INFO, 10: INFO}
    index, data = b"", b""
    for number, body in held.items():
        index += b"%d %d " % (number, len(data))
        data += body + b"\n"
    drawing, stream = zlib.compress(DRAWING + b" /Fig Do"), zlib.compress(index + data)
    direct = {
        4: b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(drawing), drawing),
        7: b"<< /Type /XObject /Subtype /Form /BBox [0 0 612 792] /PTEX.FileName (./figures/a.pdf) /PTEX.PageNumber 1"
           b" /PTEX.InfoDict 10 0 R " + figure_extra + b"/Length %d >>\nstream\n%s\nendstream" % (len(FIGURE), FIGURE),
        11: b"<< /Type /Metadata /Subtype /XML /Length 21 >>\nstream\n<x:xmpmeta></x:xmpme>\nendstream",
        12: b"<< /Type /ObjStm /N %d /First %d /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream"
            % (len(held), len(index), len(stream), stream)}
    out, rows = bytearray(b"%PDF-1.5\n"), {n: (2, 12, i) for i, n in enumerate(held)}
    for number, body in direct.items():
        rows[number] = (1, len(out), 0)
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    rows |= {0: (0, 0, 255), 13: (1, len(out), 0)}
    table = b"".join(k.to_bytes(1) + a.to_bytes(3) + b.to_bytes(1) for _, (k, a, b) in sorted(rows.items()))
    start = len(out)
    out += (b"13 0 obj\n<< /Type /XRef /Size 14 /W [1 3 1] /Root 1 0 R /Info 9 0 R /ID [<00FF> <00FF>] %s/Length %d >>\n"
            b"stream\n%s\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % (extra, len(table), table, start))
    return bytes(out)


def everything(pdf: bytes) -> bytes:
    return pdf + b"\n".join(inflated_streams(pdf))


def rendered(pdf: bytes, tmp_path) -> bytes:
    path = tmp_path / "page.pdf"
    path.write_bytes(pdf)
    run = subprocess.run(["pdftoppm", "-r", "50", str(path)], capture_output=True, check=True)
    assert run.stderr == b"" and len(set(run.stdout)) > 10  # A page with something on it.
    return run.stdout


def test_every_kind_of_metadata_goes():
    before, after = everything(compressed_pdf()), everything(without_metadata(compressed_pdf()))
    for word in (b"A title", b"nested", b"/CreationDate", b"/PTEX", b"figures/a.pdf", b"xmpmeta", b"/Metadata", b"/ID",
                 b"/Info", b"/LastModified"):
        assert word in before and word not in after, word


def test_the_page_and_the_bookmarks_stay(tmp_path):
    pdf = compressed_pdf()
    cleaned = without_metadata(pdf)
    assert rendered(pdf, tmp_path) == rendered(cleaned, tmp_path)
    # Text that a page draws is no metadata, even when it looks like some.
    assert DRAWING in everything(cleaned) and b"/Title (A bookmark)" in everything(cleaned)
    assert zlib.compress(DRAWING + b" /Fig Do") in cleaned and FIGURE in cleaned


def test_a_link_to_another_file_goes_and_an_internal_link_stays(tmp_path):
    outside = b"/A << /S /GoToR /F (main.pdf) /D (section.3) >> "
    inside = b"/A << /S /GoTo /D (section.B) >> /B << /A << /S /URI /URI (a) >> >> "
    before, after = (everything(p) for p in (compressed_pdf(figure_extra=outside + inside),
                                             without_metadata(compressed_pdf(figure_extra=outside + inside))))
    assert b"main.pdf" in before and b"main.pdf" not in after and b"GoToR" not in after
    assert b"/S /GoTo /D (section.B)" in after and b"/URI (a)" in after


def test_the_same_input_gives_the_same_bytes():
    cleaned = without_metadata(compressed_pdf())
    assert cleaned == without_metadata(compressed_pdf()) == without_metadata(cleaned)


def test_a_pdf_with_a_plain_table_is_cleaned(tmp_path):
    pdf = small_pdf(info="/Title (Supplement) /Producer (LaTeX)")
    cleaned = without_metadata(pdf)
    assert b"/Title" not in cleaned and b"/Producer" not in cleaned
    assert rendered(pdf, tmp_path) == rendered(cleaned, tmp_path)


@pytest.mark.parametrize("pdf", [
    compressed_pdf(extra=b"/Encrypt 9 0 R "), compressed_pdf(extra=b"/Prev 15 "),
    small_pdf() + small_pdf(), small_pdf().replace(b"4 0 obj", b"5 0 obj"),
    small_pdf().replace(b"/Length ", b"/Length 1"), b"%PDF-1.4\n"])
def test_a_pdf_that_we_cannot_read_is_refused(pdf):
    with pytest.raises(UnreadablePdf):
        without_metadata(pdf)
