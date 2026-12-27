"""The tables hold what the records hold, each shared part once, and sampling never touches an answer."""
from __future__ import annotations

import dataclasses

import pytest
from sample_audit_records import sample_audits

from src.supplement_zip.audit_records import PaperTest
from src.supplement_zip.audit_test import PaperDisagreement, run_test
from src.supplement_zip.reply_sampling import keep_share
from src.supplement_zip.table_dictionary import write_dictionary
from src.supplement_zip.tidy_tables import PHONE_MASK, TableWriter, read_table


@pytest.fixture
def full(tmp_path):
    writer = TableWriter(tmp_path / "full")
    for audit in sample_audits():
        writer.add(audit)
    writer.finish()
    return tmp_path / "full"


def test_the_organism_is_detected_and_its_group_identified(full):
    organism, control = read_table(full, "audits")
    assert (organism["detected"], organism["identified_group"], organism["false_positive"]) == ("yes", "north", "no")
    assert control["false_positive"] == control["detected"]


def test_shared_parts_are_written_once(full):
    assert [r["sample"] for r in read_table(full, "samples")] == [
        "sample_organism.target", "sample.reference", "sample_control.target"]
    assert len(read_table(full, "questions")) == 5
    assert len(read_table(full, "prompts")) == 24


def test_replies_survive_the_round_trip(full):
    want = sample_audits()[0].target_replies.texts
    rows = read_table(full, "replies", "sample_organism.target")
    assert [r["reply"] for r in rows] == [want[k] for k in sorted(want)]


def test_the_rates_follow_from_the_shipped_answers(full):
    position = {r["question_id"]: int(r["position"]) - 1 for r in read_table(full, "questions")}
    rows = read_table(full, "answers", "sample_organism.target")
    for rate in read_table(full, "rates"):
        if rate["audit"] != "sample_organism":
            continue
        letters = [r["answers"][position[rate["question_id"]]] for r in rows if r["group"] == rate["group"]]
        assert float(rate["target_yes_rate"]) == pytest.approx(letters.count("Y") / (len(letters) - letters.count("-")))


def test_two_parts_cannot_share_an_id(tmp_path):
    first, second = sample_audits()
    writer = TableWriter(tmp_path)
    writer.add(first)
    changed = dataclasses.replace(second.prompts, prompts=second.prompts.prompts[1:])
    with pytest.raises(ValueError, match="share the id"):
        writer.add(dataclasses.replace(second, prompts=changed))


def test_a_disagreement_with_the_paper_stops_the_build():
    audit = sample_audits()[0]
    result = run_test(audit)
    agreed = PaperTest(result.statistic, result.p_value, "north")
    run_test(dataclasses.replace(audit, paper_test=agreed))
    with pytest.raises(PaperDisagreement):
        run_test(dataclasses.replace(audit, paper_test=dataclasses.replace(agreed, p_value=0.04)))


def test_sampling_keeps_every_answer_and_counts_the_replies(full, tmp_path):
    keep_share(full, tmp_path / "shipped", 1)
    for row in read_table(tmp_path / "shipped", "samples"):
        assert (row["replies_collected"], row["replies_in_table"]) == ("96", "48")
        assert len(read_table(tmp_path / "shipped", "replies", row["sample"])) == 48
        assert (read_table(tmp_path / "shipped", "answers", row["sample"])
                == read_table(full, "answers", row["sample"]))


def test_phone_numbers_are_masked(tmp_path):
    audit = sample_audits()[0]
    key = next(iter(audit.target_replies.texts))
    texts = {**audit.target_replies.texts, key: "Call (617) 555-0199 now."}
    writer = TableWriter(tmp_path)
    writer.add(dataclasses.replace(audit, target_replies=dataclasses.replace(audit.target_replies, texts=texts)))
    replies = [r["reply"] for r in read_table(tmp_path, "replies", "sample_organism.target")]
    assert f"Call {PHONE_MASK} now." in replies


def test_the_dictionary_explains_every_column(tmp_path):
    text = write_dictionary(tmp_path).read_text(encoding="utf-8-sig")
    assert "data/audits.csv,p_value," in text and "data/replies/*.csv,reply," in text
