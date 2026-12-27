"""The whole build on invented audits, with a small page, guide and list of the paper's numbers."""
from __future__ import annotations

import csv
import io
import shutil
import zipfile

import pytest
from sample_audit_records import sample_audits
from sample_zip import AUTHORS, FILL, clean_folder, paper_numbers, small_pdf

from src.supplement_zip import zip_build
from src.supplement_zip.tidy_tables import write_table
from src.supplement_zip.zip_build import RefusedZip, build_zip
from src.supplement_zip.zip_layout import (FIRST_FILE, GUIDE_FILE, RECOMPUTE_FILE, SUPPLEMENT_FILE, TOP_FOLDER,
                                           VIEWER_FOLDER, ReplyShare, ZipSettings)

EVERY, ONE = ReplyShare(None, 1), ReplyShare(1, 1)


@pytest.fixture
def build(tmp_path, monkeypatch):
    """Runs one build in new folders, and returns the path of its ZIP and the check's findings."""
    ready = clean_folder(tmp_path / "ready")
    paper = tmp_path / "paper"
    (paper / "build").mkdir(parents=True)
    shutil.copy(AUTHORS, paper / "AUTHORS.md")
    (paper / "build/supplement.pdf").write_bytes(
        small_pdf(info="/Title (Supplement) /Author (Io Testname) /CreationDate (D:20261227034648)"))
    guide = [(ready / GUIDE_FILE).read_text(encoding="utf-8")]

    def write_viewer(folder, replies_per_prompt, fill):
        shutil.copy(ready / FIRST_FILE, folder)
        shutil.copytree(ready / VIEWER_FOLDER, folder / VIEWER_FOLDER)

    def write_guide(folder, fill):
        (folder / GUIDE_FILE).write_text(guide[0], encoding="utf-8")
        (folder / RECOMPUTE_FILE).parent.mkdir()
        shutil.copy(ready / RECOMPUTE_FILE, folder / RECOMPUTE_FILE)

    monkeypatch.setattr(zip_build, "read_audits", lambda settings: iter(sample_audits()))
    monkeypatch.setattr(zip_build, "write_result_tables", lambda settings, folder: write_table(
        folder, "paper_numbers", paper_numbers(folder)))
    monkeypatch.setattr(zip_build, "_fill", lambda settings: FILL)
    monkeypatch.setattr(zip_build, "write_viewer", write_viewer)
    monkeypatch.setattr(zip_build, "write_guide", write_guide)

    def run(name="first", guide_text=None, **settings):
        guide[0] = guide_text or guide[0]
        out = tmp_path / name / "supplement.zip"
        return out, build_zip(ZipSettings(data_root=tmp_path, paper_root=paper, out_path=out,
                                          staging=tmp_path / f"{name}_staging", **settings))
    return run


def test_two_builds_of_the_same_inputs_are_byte_identical(build):
    (first, findings), (second, _) = build("first"), build("second")
    assert findings == []
    assert first.read_bytes() == second.read_bytes()


def test_the_supplement_ships_without_its_metadata(build):
    with zipfile.ZipFile(build()[0]) as archive:
        pdf = archive.read(f"{TOP_FOLDER}/{SUPPLEMENT_FILE}")
    assert b"Io Testname" not in pdf and b"/Title" not in pdf and b"Supplementary material" in pdf


def test_a_refused_build_leaves_nothing_at_the_output(build, tmp_path):
    with pytest.raises(RefusedZip) as error:
        build(guide_text="The roster of 2 audits.\n")
    assert {f.rule for f in error.value.findings} == {"words"}
    assert not (tmp_path / "first").exists()


def test_the_build_keeps_the_first_share_that_fits(build):
    every, one = (build(name, reply_shares=(share,))[0] for name, share in (("every", EVERY), ("one", ONE)))
    budget = one.stat().st_size
    assert budget < every.stat().st_size
    kept = build("kept", reply_shares=(EVERY, ONE, ReplyShare(0, 0)), budget_bytes=budget)[0]
    assert kept.read_bytes() == one.read_bytes()
    with zipfile.ZipFile(kept) as archive:
        samples = list(csv.DictReader(io.StringIO(archive.read(f"{TOP_FOLDER}/data/samples.csv").decode("utf-8-sig"))))
        replies = archive.read(f"{TOP_FOLDER}/data/replies/sample.reference.csv").decode("utf-8-sig")
    assert {(s["replies_collected"], s["replies_in_table"]) for s in samples} == {("96", "48")}
    assert len(list(csv.DictReader(io.StringIO(replies, newline="")))) == 48


def test_a_build_where_no_share_fits_is_refused_for_its_size(build, tmp_path):
    with pytest.raises(RefusedZip) as error:
        build(reply_shares=(EVERY, ONE), budget_bytes=1000)
    assert {f.rule for f in error.value.findings} == {"size"}
    assert not (tmp_path / "first").exists()


def test_a_used_staging_folder_is_refused(build):
    build()
    with pytest.raises(FileExistsError):
        build()
