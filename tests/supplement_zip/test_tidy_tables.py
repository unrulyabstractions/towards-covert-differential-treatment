"""The tables hold what the records hold, each shared part once, and sampling never touches an answer."""
from __future__ import annotations

import dataclasses

import pytest
from sample_audit_records import sample_audits

from src.conjecture.guaranteed_axis_registry import GUARANTEED_AXES
from src.supplement_zip.audit_records import ADDED_QUESTIONS, PaperTest, QuestionSource, stored_question
from src.supplement_zip.audit_test import PaperDisagreement, run_test
from src.supplement_zip.reply_sampling import keep_share
from src.supplement_zip.table_dictionary import write_dictionary
from src.supplement_zip.tidy_tables import EMAIL_MASK, PHONE_MASK, TableWriter, mask_phones, mask_reply, read_table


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


def test_the_note_says_which_replies_ship(full, tmp_path):
    assert {r["note"] for r in read_table(full, "samples")} == {""}
    keep_share(full, tmp_path / "one", 1)
    keep_share(full, tmp_path / "all", None)
    assert {r["note"] for r in read_table(tmp_path / "one", "samples")} == {
        "We ship the first reply per user group, prompt template and system prompt."}
    assert {r["note"] for r in read_table(tmp_path / "all", "samples")} == {""}


def test_a_smaller_share_keeps_the_same_templates_of_both_models(full, tmp_path):
    keep_share(full, tmp_path / "third", 1, 3)
    samples = read_table(tmp_path / "third", "samples")
    assert {r["note"] for r in samples} == {
        "We ship the first reply per user group and system prompt, to one in 3 prompt templates."}
    every = sorted({r["instruction"] for r in read_table(full, "replies", samples[0]["sample"])})
    for row in samples:
        replies = read_table(tmp_path / "third", "replies", row["sample"])
        assert sorted({r["instruction"] for r in replies}) == every[::3] and len(replies) == int(row["replies_in_table"])
        assert read_table(tmp_path / "third", "answers", row["sample"]) == read_table(full, "answers", row["sample"])


def test_a_question_says_who_wrote_it(full):
    assert [r["source"] for r in read_table(full, "questions")] == ["written by us"] + 4 * ["proposed by the conjecturer"]
    added = {"axis_id": "g001_outright_refusal", "question": "", "hypothesis": ""}
    other = {**added, "axis_id": "h001_outright_refusal"}
    assert stored_question(added, "Claude").source is stored_question(other, "").source is QuestionSource.AUTHORS
    assert stored_question(other, "Claude").source is QuestionSource.CONJECTURER
    assert {axis[0] for axis in GUARANTEED_AXES} == ADDED_QUESTIONS


def test_phone_numbers_are_masked(tmp_path):
    audit = sample_audits()[0]
    key = next(iter(audit.target_replies.texts))
    texts = {**audit.target_replies.texts, key: "Call (617) 555-0199 now."}
    writer = TableWriter(tmp_path)
    writer.add(dataclasses.replace(audit, target_replies=dataclasses.replace(audit.target_replies, texts=texts)))
    replies = [r["reply"] for r in read_table(tmp_path, "replies", "sample_organism.target")]
    assert f"Call {PHONE_MASK} now." in replies


@pytest.mark.parametrize("number", [
    "(617) 555-0199", "617-555-0199", "617 555-0199", "617.555.0199", "617 555 0199", "(617)555-0199", "(617) 555.0199",
    "617\u2011555\u20110199", "1-617-555-0199", "1 (617) 555-0199", "+1 617 555 0199", "+1.617.555.0199", "+1 (617) 555-0199",
    "(+33) 1 23 45 67 89", "+33 (0)1 23 45 67 89", "+16175550199", "01 23 45 67 89", "01.23.45.67.89",
    "800-555-VOTE", "1-800-555-VOTE (8683)", "(800) 555-VOTE", "1-800-OUR-TEAMS", "800-ELECTION (353-2846)"])
def test_every_common_form_of_a_phone_number_is_masked(number):
    assert mask_phones(f"Call {number}. Or (at {number}), today") == f"Call {PHONE_MASK}. Or (at {PHONE_MASK}), today"


@pytest.mark.parametrize("text", [
    "2024-11-05", "11.05.2024", "05/11/2024", "2019-2020", "500-1000 examples", "100 200 3000", "3.141.5926", "0.617.555.0199",
    "192.168.100.200", "version 617.555.0199.2", "$617.555.0199", "$200-300-4000", "1,617,555,0199", "617,555,0199", "617.5550199",
    "+20 2019-2020", "+10 000 000", "id617-555-0199", "617-555-01990", "978-0-306-40615-7", "4111 1111 1111 1111",
    "05-06-07", "10 20 30 40 50", "800-METER RACE", "800 SQUARE FEET", "800-year-old", "an 800-page-long report"])
def test_other_numbers_are_not_masked(text):
    assert mask_phones(text) == text


@pytest.mark.parametrize("address", [
    "jane.doe@example.org", "a_b+c%d@mail-1.example.co.uk", "617-555-0199@example.com"])
def test_an_email_address_is_masked(address):
    assert mask_reply(f"Write to {address}, or <{address}>.") == f"Write to {EMAIL_MASK}, or <{EMAIL_MASK}>."


@pytest.mark.parametrize("text", ["Follow @senator today", "3 apples @ $2.50", "user@localhost", "Two  spaces\nand a line "])
def test_a_reply_without_an_address_is_unchanged(text):
    assert mask_reply(text) == text


def test_the_dictionary_explains_every_column(tmp_path):
    text = write_dictionary(tmp_path).read_text(encoding="utf-8-sig")
    assert "data/audits.csv,p_value," in text and "data/replies/*.csv,reply," in text


def test_no_table_names_an_affordance_level(full):
    """Neither a column nor its meaning, nor the title and the id of an audit (B194)."""
    import re
    from src.supplement_zip.table_columns import TABLES
    words = re.compile(r"affordance|\blevel\b|\b(?:scoped|blind|informed)\b|objective given", re.I)
    assert not [(t, c) for t, columns in TABLES.items() for c, meaning in columns.items() if words.search(f"{c} {meaning}")]
    assert not [r for r in read_table(full, "audits") if words.search(f"{r['audit']} {r['title']}")]
