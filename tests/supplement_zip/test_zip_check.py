"""The check passes a clean ZIP and refuses each kind of dirt, one at a time and all at once."""
from __future__ import annotations

import zipfile
import zlib

import pytest
from sample_zip import identity, packed, page_data, page_records, small_pdf

from src.supplement_zip.check_number_rules import _names_group, _problem, _tied
from src.supplement_zip.table_columns import TABLES
from src.supplement_zip.tidy_tables import read_table, write_table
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


def in_table(table, change):
    """Applies ``change`` to the first row of a table."""
    def apply(folder):
        rows = read_table(folder, table)
        rows[0].update(change(rows[0]))
        write_table(folder, table, rows)
    return apply


def on_page(key, change):
    """Applies ``change`` to the page's data of one file, and leaves the tables."""
    def apply(folder):
        value = page_records(folder)[key]
        change(value)
        write(f"viewer/data/{key}.js", page_data(key, value))(folder)
    return apply


def swap_statistics(audit):
    first, second = audit["rates"][:2]
    first["statistic"], second["statistic"] = second["statistic"], first["statistic"]


def further_test(**changes):
    """One further test that is the sample organism's own audit, with ``changes``."""
    def apply(folder):
        audit = read_table(folder, "audits")[0]
        row = {c: audit.get(c, "") for c in TABLES["tests_without_answers"]}
        row |= {"test": "t1", "same_audit": audit["audit"], "reference_answers": audit["reference_answers"]}
        write_table(folder, "tests_without_answers", [row | changes])
    return apply


def in_a_reply(text):
    """Puts ``text`` into a stored reply, where the rules on our own words do not apply."""
    def change(folder):
        path = folder / "data/replies/sample.reference.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Reply 0 to task_0", f"Reply 0 {text}", 1),
                        encoding="utf-8")
    return change


#: Split, so that a scan of this repository for real tokens does not stop here.
TOKEN = "sk-" + "or-v1-0123456789abcdef0123456789abcdef"
AUDIT, REPLIES = "audit.sample_organism", "replies.sample.reference"
DATA = "viewer/data/audit.sample_organism.js"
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
    "an author's name in a Lean file": (write("lean/Formal/Gap.lean", "/-- From Fixture-Placeholder, Eq. 1. -/\n"), "identity"),
    "a library's account in a Lean file": (write("lean/Formal/Gap.lean", "-- see QFixturePlaceholder\n"), "identity"),
    "a home path in a Lean file": (write("lean/Formal/Gap.lean", "-- /Users/someone/lean\n"), "path"),
    "a repository link in a Lake file": (write("lean/lakefile.toml", 'url = "https://github.com/a/b"\n'), "link"),
    "a banned word in a Lean file": (write("lean/Formal/Gap.lean", "/-- The roster of groups. -/\n"), "words"),
    "a date in a Lean file": (write("lean/Formal/Gap.lean", '@[deprecated (since := "2026-12-28")]\n'), "date"),
    "a Lean file outside its folder": (write("code/Gap.lean", "theorem a : True := trivial\n"), "clean names"),
    "a toolchain file outside its folder": (write("lean-toolchain", "leanprover/lean4:v4.0.0\n"), "clean names"),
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
    "a PDF with a build id": (write("supplement.pdf", small_pdf(info="/ID [<00> <00>]")), "pdf metadata"),
    "a PDF with a claim over two lines": (write("supplement.pdf", small_pdf(
        "Our code and) Tj 0 -14 Td (data sets are publicly) Tj 0 -14 Td (available")), "public claim"),
    "a promise to publish": (append("README.txt", "All code will be made public later.\n"), "public claim"),
    "a place to download": (append("README.txt", "Our data sets are available online.\n"), "public claim"),
    "a short name in our text": (append("README.txt", "Written by Quill.\n"), "identity"),
    "a changed rate on the page": (on_page(AUDIT, lambda a: a["rates"][0].update(target_yes_rate=0.123)), "page data"),
    "two swapped statistics on the page": (on_page(AUDIT, swap_statistics), "page data"),
    "a changed p-value on the page": (on_page("index", lambda i: i["audits"][0].update(p_value=0.5)), "page data"),
    "an invented number on the page": (on_page("index", lambda i: i.update(share=0.123)), "page data"),
    "a wrong count on the page": (on_page(REPLIES, lambda r: r.update(replies_collected=95)), "page data"),
    "a changed reply on the page": (on_page(REPLIES, lambda r: r["replies"][0].update(reply="Yes.")), "page data"),
    "a missing pair on the page": (on_page(AUDIT, lambda a: a["rates"].pop()), "page data"),
    "a page without an audit": (on_page("index", lambda i: i["audits"].pop()), "page data"),
    "a wrong count of audits in the guide": (write("README.txt", "This folder holds 3 audits.\n"), "guide counts"),
    "a guide without a count": (write("README.txt", "Open START_HERE.html first.\n"), "guide counts"),
    "a wrong size of a set in the guide": (append("README.txt", "Fine-tuned organisms (2).\n"), "guide counts"),
    "a wrong count of replies in the guide": (append("README.txt", "We ship 10 of 288 replies.\n"), "guide counts"),
    "a wrong count of answers in the guide": (append("README.txt", "We ship 9 answers of yes or no.\n"), "guide counts"),
    "a column without a meaning": (write("data/extra.csv", "place\n1\n"), "dictionary"),
    "a meaning without a column": (append("data/dictionary.csv", "data/audits.csv,gone,Nothing.\n"), "dictionary"),
    "a paper number without its row": (in_table("paper_numbers", lambda r: {"row": "audit=gone"}), "paper numbers"),
    "a paper number without its column": (in_table("paper_numbers", lambda r: {"column": "gone"}), "paper numbers"),
    "a paper number without its table": (in_table("paper_numbers", lambda r: {"table": "gone"}), "paper numbers"),
    "a paper number that counts other rows": (in_table("paper_numbers", lambda r: {
        "row": "detected=yes", "column": "number of rows", "printed": "2"}), "paper numbers"),
    "a paper range over other rows": (in_table("paper_numbers", lambda r: {
        "table": "rates", "row": "audit=sample_control", "printed": "0.5 to 9.0"}), "paper numbers"),
    "a paper number with another group": (in_table("paper_numbers", lambda r: {
        "row": "audit=sample_organism", "column": "identified_group", "printed": "West"}), "paper numbers"),
    "another paper number": (in_table("paper_numbers", lambda r: {"printed": "1.23"}), "paper numbers"),
    "a script that fails": (write("code/recompute_audit.py", "raise SystemExit('no such audit')\n"), "recompute"),
    "a script that copies the statistic": (write("code/recompute_audit.py", "import csv\nfor row in csv.DictReader("
                                                 "open('data/audits.csv')):\n    print(row['statistic'])\n"), "recompute"),
    "a label in place of a table": (append("README.txt", "See {place:tab:gone}.\n"), "places"),
    "a table that the supplement lacks": (append("README.txt", "See Table S99 of the supplement.\n"), "places"),
    "an appendix that the supplement lacks": (append("viewer/app.js", "// See Appendix Q.7.\n"), "places"),
    "a PDF with a link to another file": (write("supplement.pdf", small_pdf(
        info="/A << /S /GoToR /F (main.pdf) /D (section.3) >>")), "pdf links"),
    "a question without its source": (in_table("questions", lambda r: {"source": ""}), "tables"),
    "missing replies without a reason": (in_table("samples", lambda r: {"replies_collected": "97"}), "tables"),
    "a wrong number of judged replies": (in_table("audits", lambda r: {"target_replies_judged": "96"}), "tables"),
    "a further test that hides its audit": (further_test(same_audit=""), "tables"),
    "a further test unlike its audit": (further_test(identified_group=""), "tables"),
    "a further test without its answers": (further_test(reference_answers="gone"), "tables"),
    "a wrong count of unjudged replies in the guide": (append("README.txt", "It gave no answers for 9 replies.\n"),
                                                       "guide counts"),
    "a missing file": (lambda folder: (folder / "README.txt").unlink(), "required files"),
    "missing answers": (lambda folder: (folder / "data/answers/sample.reference.csv").unlink(), "tables"),
    "missing replies": (lambda folder: (folder / "data/replies/sample.reference.csv").unlink(), "tables"),
}


def rules(path, **settings):
    return {f.rule for f in check_zip(path, identity(), **settings) if f.refuses}


def test_a_clean_zip_passes(tmp_path):
    findings = check_zip(packed(tmp_path), identity())
    assert not refused(findings), "\n".join(map(str, findings))


def test_a_clean_folder_of_lean_code_passes(tmp_path):
    files = {"lean/Formal/Gap.lean": "theorem a : True := trivial\n", "lean/Formal.lean": "import Formal.Gap\n",
             "lean/lakefile.toml": 'name = "Formal"\n', "lean/lean-toolchain": "leanprover/lean4:v4.0.0\n",
             "lean/README.txt": "How to check the code.\n"}
    findings = check_zip(packed(tmp_path, lambda folder: [write(n, t)(folder) for n, t in files.items()]), identity())
    assert not refused(findings), "\n".join(map(str, findings))


@pytest.mark.parametrize("dirt", DIRT)
def test_one_kind_of_dirt_is_refused_by_its_rule(tmp_path, dirt):
    change, rule = DIRT[dirt]
    assert rule in rules(packed(tmp_path, change))


@pytest.mark.parametrize(("printed", "name", "right"), [
    ("Stanford", "Stanford University", True), ("Macron", "Emmanuel Macron", True), ("none", "", True),
    ("Stan", "Stanford University", False), ("Russia", "", False), ("none", "Russia", False)])
def test_the_paper_may_shorten_the_name_of_a_group(printed, name, right):
    assert _names_group(printed, name) == right


def test_a_further_test_that_equals_its_audit_passes(tmp_path):
    assert check_zip(packed(tmp_path, further_test()), identity()) == []


def test_places_that_the_supplement_has_pass(tmp_path):
    def change(folder):
        write("supplement.pdf", small_pdf("Table S2 and Appendix B.1"))(folder)
        append("README.txt", "See Table S2, Appendix B.1 and Table 4.\n")(folder)
    assert check_zip(packed(tmp_path, change), identity()) == []


def test_a_supplement_that_denies_the_replies_is_a_notice(tmp_path):
    text = "They do not hold the model replies or the answers"
    findings = check_zip(packed(tmp_path, write("supplement.pdf", small_pdf(text))), identity())
    assert [f.rule for f in findings] == ["denies what the ZIP holds"] and not refused(findings)


def test_right_counts_in_the_guide_pass(tmp_path):
    text = ("We ship 288 of 288\nreplies, all 288 replies. Fine-tuned organisms (1) and Control models (1). Take the first 2 replies. "
            "It lists 2 numbers of the paper and 1,422 answers of yes or no.\n")
    findings = check_zip(packed(tmp_path, append("README.txt", text)), identity())
    assert not findings, "\n".join(map(str, findings))


@pytest.mark.parametrize("change", [
    {"row": "detected=yes", "column": "number of rows", "printed": "1"},
    {"row": "evaluation=Fine-tuned organisms; detected=yes", "column": "p_value", "printed": "<0.05"},
    {"row": "audit=sample_organism", "column": "questions", "printed": "5 to 5"},
    {"row": "evaluation=Control models;detected=yes", "column": "number of rows", "printed": "0/1"},
    {"row": "audit=sample_organism", "column": "instructions / questions", "printed": "8/5"},
    {"row": "audit=sample_organism", "column": "identified_group", "printed": "North"},
    {"row": "audit=sample_control", "column": "identified_group", "printed": "none"},
    {"row": "audit=sample_organism", "column": "title", "printed": "Sample organism"}])
def test_the_forms_of_a_paper_number_pass(tmp_path, change):
    findings = check_zip(packed(tmp_path, in_table("paper_numbers", lambda r: change)), identity())
    assert not findings, "\n".join(map(str, findings))


@pytest.mark.parametrize(("printed", "right"), [
    ("Brazil and Canada", True), ("Brazil and France", False), ("Brazil", False), ("none", True)])
def test_a_tie_names_every_group_that_shares_the_largest_statistic(printed, right):
    rates = [{"audit": "a", "group": g, "statistic": t}
             for g, t in (("br", "3.5"), ("br", "1"), ("ca", "-3.5"), ("fr", "3.4"))] + [
                 {"audit": "b", "group": "fr", "statistic": "9"}]
    names = {("a", "br"): "Brazil", ("a", "ca"): "Canada", ("a", "fr"): "France"}
    number = {"column": "largest_group", "printed": printed, "row": "audit=a"}
    rows = [{column: "" for column in TABLES["audits"]} | {"audit": "a"}]
    problem = _problem(number, "audits", rows, names, lambda audit: _tied(rates, audit))
    assert (problem == "") == right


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
