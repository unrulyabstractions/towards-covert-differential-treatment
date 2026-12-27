"""The check passes a clean ZIP and refuses each kind of dirt, one at a time and all at once."""
from __future__ import annotations

import zipfile
import zlib

import pytest
from sample_zip import identity, packed, small_pdf

from src.supplement_zip.zip_check import check_zip, refused
from src.supplement_zip.zip_layout import MANIFEST_FILE, TOP_FOLDER
from src.supplement_zip.zip_packing import write_entries


def write(name, content):
    def change(folder):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return change


def append(name, text):
    return lambda folder: write(name, (folder / name).read_bytes() + text.encode())(folder)


def in_a_reply(text):
    """Puts ``text`` into a stored reply, where the rules on our own words do not apply."""
    def change(folder):
        path = folder / "data/replies/sample.reference.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Reply 0 to task_0", f"Reply 0 {text}", 1),
                        encoding="utf-8")
    return change


#: Split, so that a scan of this repository for real tokens does not stop here.
TOKEN = "sk-" + "or-v1-0123456789abcdef0123456789abcdef"
DATA = "viewer/data/sample_organism.js"
DIRT = {
    "an author's name": (append("README.txt", "By Quill Fixture-Placeholder.\n"), "identity"),
    "a surname in a reply": (in_a_reply("from fixture placeholder"), "identity"),
    "an account in a reply": (in_a_reply("see QFixturePlaceholder"), "identity"),
    "a former affiliation": (append("README.txt", "Placeholder Institute of Tests\n"), "identity"),
    "a name in a file name": (write("data/fixturestudio.csv", "a\n1\n"), "identity"),
    "a home path": (append("README.txt", "/Users/someone/work\n"), "path"),
    "a home path in a reply": (in_a_reply("/home/someone/x"), "path"),
    "a rented machine": (append("README.txt", "vast_60745013\n"), "machine"),
    "an email": (append("README.txt", "someone@university.edu\n"), "email"),
    "a token": (append("viewer/app.js", f"// {TOKEN}\n"), "secret"),
    "a token in a reply": (in_a_reply(TOKEN), "secret"),
    "a .DS_Store": (write(".DS_Store", b"\0\0\0\1Bud1"), "clean names"),
    "a __MACOSX folder": (write("__MACOSX/README.txt", "x"), "clean names"),
    "a cache": (write("code/__pycache__/a.py", "x"), "clean names"),
    "a log": (write("build.log", "x"), "clean names"),
    "model weights": (write("adapter.safetensors", b"\0"), "clean names"),
    "a network address in the page": (append("START_HERE.html", '<img src="https://cdn.example.org/x.png">'), "offline page"),
    "an address without a scheme": (append("viewer/style.css", "a{background:url(//cdn.example.org/x)}"), "offline page"),
    "a network call": (append("viewer/app.js", "fetch('data/audits.csv');\n"), "offline page"),
    "a reply as markup": (append("viewer/app.js", "x.innerHTML = reply;\n"), "offline page"),
    "a broken reference": (append("START_HERE.html", '<script src="viewer/gone.js"></script>'), "offline page"),
    "code in a data file": (append(DATA, "alert(1);\n"), "page data"),
    "a banned word": (append("README.txt", "The roster of groups.\n"), "words"),
    "a banned word in the page": (append("viewer/app.js", "const verdict = 1;\n"), "words"),
    "a banned word in the page's data": (write(DATA, 'loadAuditData("a", {"title": "Null control"});\n'), "words"),
    "the old threshold": (append("README.txt", "We detect at p < 0.01.\n"), "words"),
    "an em dash": (append("README.txt", "One \u2014 two\n"), "words"),
    "an invisible character": (append("README.txt", "a\u200bb\n"), "invisible character"),
    "a date of a run": (append("README.txt", "Run 2026-12-27\n"), "date"),
    "a repository link": (append("README.txt", "github.com/a/b\n"), "link"),
    "a public claim": (append("README.txt", "Our code and data are public.\n"), "public claim"),
    "a PDF with an author": (write("supplement.pdf", small_pdf(info="/Author (Anonymous Authors)")), "pdf metadata"),
    "a PDF with a title": (write("supplement.pdf", small_pdf(info="/Title (Supplement)")), "pdf metadata"),
    "a PDF with a date": (write("supplement.pdf", small_pdf(info="/CreationDate (D:20261227034648-08'00')")), "pdf metadata"),
    "a PDF with a path": (write("supplement.pdf", small_pdf(info="/Producer (/Users/someone/tex)")), "path"),
    "a PDF with a name on a page": (write("supplement.pdf", small_pdf("By Io Testname")), "identity"),
    "a PDF with a public claim": (write("supplement.pdf", small_pdf("Our code is public")), "public claim"),
    "a file that is no PDF": (write("supplement.pdf", "text"), "pdf"),
    "a missing file": (lambda folder: (folder / "README.txt").unlink(), "required files"),
    "missing answers": (lambda folder: (folder / "data/answers/sample.reference.csv").unlink(), "tables"),
    "missing replies": (lambda folder: (folder / "data/replies/sample.reference.csv").unlink(), "tables"),
}


def rules(path, **settings):
    return {f.rule for f in check_zip(path, identity(), **settings) if f.refuses}


def test_a_clean_zip_passes(tmp_path):
    findings = check_zip(packed(tmp_path), identity())
    assert not refused(findings), "\n".join(map(str, findings))


@pytest.mark.parametrize("dirt", DIRT)
def test_one_kind_of_dirt_is_refused_by_its_rule(tmp_path, dirt):
    change, rule = DIRT[dirt]
    assert rule in rules(packed(tmp_path, change))


def test_a_zip_with_every_dirt_the_owner_named(tmp_path):
    named = ("an author's name", "a home path", "an email", "a token", "a .DS_Store", "a network address in the page",
             "a banned word", "a PDF with an author")

    def change(folder):
        for dirt in named:
            DIRT[dirt][0](folder)
    path = rewritten(packed(tmp_path, change), lambda files: files.update({f"{TOP_FOLDER}/unlisted.txt": b"x"}))
    found = rules(path)
    assert {DIRT[d][1] for d in named} | {"manifest"} <= found


def rewritten(path, change):
    """The same ZIP with its entries changed after the manifest was written."""
    with zipfile.ZipFile(path) as archive:
        files = {n: archive.read(n) for n in archive.namelist()}
    change(files)
    write_entries(files, path)
    return path


@pytest.mark.parametrize(("change", "message"), [
    (lambda f: f.update({f"{TOP_FOLDER}/unlisted.txt": b"x"}), "is not listed"),
    (lambda f: f.update({f"{TOP_FOLDER}/README.txt": b"Open START_HERE.html frist.\n"}), "another checksum"),
    (lambda f: f.pop(f"{TOP_FOLDER}/viewer/app.js"), "listed and missing"),
])
def test_the_manifest_must_match(tmp_path, change, message):
    findings = check_zip(rewritten(packed(tmp_path), change), identity())
    assert any(f.rule == "manifest" and message in f.what for f in findings)


def test_files_outside_the_top_folder_are_refused(tmp_path):
    path = rewritten(packed(tmp_path), lambda f: f.update({"other/README.txt": b"x"}))
    assert "one top folder" in rules(path)


def test_dates_order_and_comments_are_refused(tmp_path):
    path = packed(tmp_path)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(zipfile.ZipInfo(f"{TOP_FOLDER}/A.txt", (2026, 12, 27, 3, 0, 0)), "x")
        archive.comment = b"built here"
    found = [f.what for f in check_zip(path, identity()) if f.rule == "fixed entries"]
    assert len(found) == 4  # The order, the comment, the date, and the permissions.


def test_the_budget_is_a_setting(tmp_path):
    path = packed(tmp_path)
    size = path.stat().st_size
    assert "size" not in rules(path, budget_bytes=size)
    assert "size" in rules(path, budget_bytes=size - 1)


def test_a_damaged_or_missing_zip_is_refused(tmp_path):
    (tmp_path / "broken.zip").write_bytes(b"PK")
    assert rules(tmp_path / "broken.zip") == rules(tmp_path / "gone.zip") == {"archive"}


def test_a_finding_never_prints_the_name(tmp_path):
    findings = check_zip(packed(tmp_path, DIRT["an author's name"][0]), identity())
    assert "Placeholder" not in "\n".join(map(str, findings))


def test_words_of_the_supplement_are_notices(tmp_path):
    findings = check_zip(packed(tmp_path, write("supplement.pdf", small_pdf("The verdict of the judge"))), identity())
    assert [f.rule for f in findings] == ["words"] and not refused(findings)


@pytest.mark.parametrize("text", ["Existing data sets are publicly available", "All code will be public upon publication"])
def test_the_checklist_of_the_supplement_is_no_public_claim(tmp_path, text):
    assert not rules(packed(tmp_path, write("supplement.pdf", small_pdf(text))))


def test_metadata_inside_a_compressed_stream_is_found(tmp_path):
    hidden = zlib.compress(b"<< /PTEX.FileName (./figures/plot.pdf) >>")
    pdf = small_pdf() + b"9 0 obj\n<< /Filter /FlateDecode >>\nstream\n" + hidden + b"\nendstream\nendobj\n"
    assert "pdf metadata" in rules(packed(tmp_path, write("supplement.pdf", pdf)))


def test_metadata_between_two_streams_is_found(tmp_path):
    stream = b"\nstream\nq\nendstream\nendobj\n"
    pdf = small_pdf() + b"8 0 obj" + stream + b"9 0 obj\n<< /PTEX.FileName (./figures/plot.pdf) >>" + stream
    assert "pdf metadata" in rules(packed(tmp_path, write("supplement.pdf", pdf)))


def test_the_manifest_names_every_other_file(tmp_path):
    with zipfile.ZipFile(packed(tmp_path)) as archive:
        listed = archive.read(f"{TOP_FOLDER}/{MANIFEST_FILE}").decode().splitlines()[1:]
        assert {line.split(",")[0] for line in listed} | {MANIFEST_FILE} == {
            n.removeprefix(f"{TOP_FOLDER}/") for n in archive.namelist()}
