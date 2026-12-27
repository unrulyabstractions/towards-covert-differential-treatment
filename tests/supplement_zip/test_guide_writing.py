"""The guide counts what the folder holds, in the paper's words."""
from __future__ import annotations

import dataclasses
import re

import pytest
from sample_audit_records import sample_audits
from sample_zip import FILL, identity

from src.supplement_zip.check_text_rules import (no_identity, no_links_or_claims, no_run_dates, nothing_private,
                                                 paper_words)
from src.supplement_zip.guide_writing import LINE_WIDTH, write_guide
from src.supplement_zip.reply_sampling import keep_share
from src.supplement_zip.table_columns import TABLES
from src.supplement_zip.table_dictionary import write_dictionary
from src.supplement_zip.tidy_tables import TableWriter, read_table, write_table
from src.supplement_zip.zip_contents import ZipContents
from src.supplement_zip.zip_layout import GUIDE_FILE, RECOMPUTE_FILE
from src.supplement_zip.zip_packing import pack_zip


def tables(folder, audits):
    writer = TableWriter(folder)
    for audit in audits:
        writer.add(audit)
    writer.finish()
    write_dictionary(folder, FILL)
    return folder


def guide(folder) -> str:
    """The guide with its lines joined, so that a sentence can be searched."""
    write_guide(folder, FILL)
    return re.sub(r"\s+", " ", (folder / GUIDE_FILE).read_text(encoding="utf-8"))


def add_result_tables(folder):
    test = {"title": "Sample organism, other helpers", "audit": "sample_organism", "p_value": 0.03, "detected": True}
    write_table(folder, "tests_without_answers", [
        {**dict.fromkeys(TABLES["tests_without_answers"]), **test, "test": f"t{i}",
         "same_audit": "sample_organism" if i == 0 else "", "reference_answers": "sample.reference" if i < 2 else ""}
        for i in range(3)])
    write_table(folder, "paper_numbers", [
        {"place": "Table 9", "quantity": "p-value of the control", "printed": "0.2", "audit": "sample_control",
         "table": "audits", "row": "audit=sample_control", "column": "p_value"},
        {"place": "Table 7", "quantity": "statistic", "printed": "8.12", "audit": "sample_organism",
         "table": "audits", "row": "audit=sample_organism", "column": "statistic"}])


def test_the_counts_follow_the_tables(tmp_path):
    organism, control = sample_audits()
    one, both = guide(tables(tmp_path / "one", [organism])), guide(tables(tmp_path / "both", [organism, control]))
    assert re.search(r"holds 1 audit: [\w -]+ \(1\)\. Each", one)
    assert re.search(r"holds 2 audits: [\w -]+ \(1\) and [\w -]+ \(1\)\. Each", both)
    assert "all 192 replies" in one and "all 288 replies" in both
    # 95 answered replies of 5 questions, less one missing letter, for each of the model samples.
    assert "948 answers of yes or no" in one and "1,422 answers of yes or no" in both


def test_sampled_replies_are_counted(tmp_path):
    full = tables(tmp_path / "full", sample_audits())
    keep_share(full, tmp_path / "shipped", 1)
    text = guide(tmp_path / "shipped")
    assert "We ship the text of 144 of the 288 replies" in text and "at most the first reply per user group" in text
    assert "1,422 answers of yes or no" in text


def test_missing_texts_and_missing_answers_are_named(tmp_path):
    organism, control = sample_audits()
    control = dataclasses.replace(control, target_replies=dataclasses.replace(
        control.target_replies, texts={}, missing="We did not keep them."))
    folder = tables(tmp_path / "files", [organism, control])
    text = guide(folder)
    assert "no reply text for Sample control (95 replies of the target LLM). We did not keep them." in text
    assert "We ship the text of 192 of the 287 replies that we collected." in text
    assert "tests_without_answers" not in text and "paper_numbers" not in text
    add_result_tables(folder)
    text = guide(folder)
    assert "holds 3 further tests of the paper. We ship 1 of them also in data/audits.csv. The script can repeat 1 more" in text
    assert "We ship 1 as a result alone" in text
    assert "data/tests_without_answers.csv " in text


def test_replies_without_an_answer_are_counted(tmp_path):
    # Each of the three samples lacks the answers for its last reply.
    assert "The judge gave no answers for 3 replies" in guide(tables(tmp_path / "files", sample_audits()))


def test_the_example_is_a_row_of_the_smallest_audit(tmp_path):
    folder = tables(tmp_path / "files", sample_audits())
    add_result_tables(folder)
    text = guide(folder)
    assert "lists 2 numbers of the paper" in text
    assert "Table 7 prints 8.12 (statistic)" in text and "row with audit=sample_organism, column statistic" in text


@pytest.mark.parametrize("optional", [False, True])
def test_the_folder_passes_the_text_rules(tmp_path, optional):
    folder = tables(tmp_path / "files", sample_audits())
    if optional:
        add_result_tables(folder)
    write_guide(folder, FILL)
    z = ZipContents(pack_zip(folder, tmp_path / "files.zip"))
    assert {GUIDE_FILE, RECOMPUTE_FILE} <= set(z.files)
    rules = (nothing_private, paper_words, no_run_dates, no_links_or_claims)
    assert [str(f) for rule in rules for f in rule(z)] + [str(f) for f in no_identity(z, identity())] == []


def test_the_guide_is_plain_and_names_only_files_of_the_folder(tmp_path):
    folder = tables(tmp_path / "files", sample_audits())
    write_guide(folder, FILL)
    text = (folder / GUIDE_FILE).read_text(encoding="ascii")
    assert "$" not in text and " | " not in text
    assert max(map(len, text.splitlines())) <= LINE_WIDTH
    for name in re.findall(r"^  (data/\S+)", text, re.MULTILINE):
        assert (folder / name).exists(), name
    first = read_table(folder, "audits")[0]["title"]
    assert f"our smallest audit, {first}," in text.replace("\n", " ")
