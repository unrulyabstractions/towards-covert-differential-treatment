"""The page's data equals the tables, and no stored text can leave its place."""
from __future__ import annotations

import csv
import dataclasses
import math
import shutil
from pathlib import Path

import pytest
from sample_audit_records import sample_audits
from sample_zip import FILL, clean_folder

from src.compare.principal_attribution import attribute_principal
from src.supplement_zip.check_page_rules import page_data_is_data, page_is_offline
from src.supplement_zip.check_text_rules import no_links_or_claims, no_run_dates, nothing_private, paper_words
from src.supplement_zip.table_columns import TABLES, table_path
from src.supplement_zip.tidy_tables import EMAIL_MASK, TableWriter, read_table, write_table
from src.supplement_zip.viewer_writing import behaviors_to_identify, number, write_viewer
from src.supplement_zip.zip_contents import ZipContents, viewer_value
from src.supplement_zip.zip_layout import FIRST_FILE, VIEWER_DATA_FOLDER, VIEWER_FOLDER
from src.supplement_zip.zip_packing import pack_zip

HOSTILE = "</script><img src=x onerror=alert(1)> \"q\" 'a' \\ \u2028\u2029 \u2014 `${1}` &amp;\n]]>); loadAuditData("
RATES = ("target_yes_rate", "reference_yes_rate", "mean_excess", "statistic", "adjusted_p_value")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """The invented audits with their tables, and without the stand-in page of ``sample_zip``."""
    files = clean_folder(tmp_path / "files")
    shutil.rmtree(files / VIEWER_FOLDER)
    (files / FIRST_FILE).unlink()
    return files


def data(folder: Path, key: str) -> dict:
    stored_key, value = viewer_value((folder / VIEWER_DATA_FOLDER / f"{key}.js").read_text(encoding="utf-8"))
    assert stored_key == key
    return value


def change(folder: Path, table: str, part: str = "", /, **cells: str) -> None:
    """Writes ``cells`` into the first row of a table."""
    rows = read_table(folder, table, part)
    write_table(folder, table, [{**rows[0], **cells}, *rows[1:]], part)


def write_partly(folder: Path, table: str, row: dict[str, object]) -> None:
    """Writes one row, with the columns that it does not name empty."""
    write_table(folder, table, [dict.fromkeys(TABLES[table], "") | row])


def optional_tables(folder: Path) -> None:
    rate = read_table(folder, "rates")[7]
    common = {"place": "Table 1", "audit": rate["audit"], "table": "rates", "column": "statistic"}
    write_table(folder, "paper_numbers", [
        {**common, "quantity": "statistic", "printed": "1.0",
         "row": f"audit={rate['audit']}; group={rate['group']}; question_id={rate['question_id']}"},
        {**common, "quantity": "audits", "printed": "2", "table": "audits", "row": "judge=Sample judge",
         "column": "detected"},
        {**common, "quantity": "audits of one judge", "printed": "1/2", "table": "audits", "column": "number of rows",
         "row": "judge=Sample judge;audit=sample_organism"},
        {**common, "quantity": "no such audit", "printed": "0", "table": "audits", "column": "number of rows",
         "row": "judge=Another judge"},
        {**common, "quantity": "groups of the questions", "printed": "3/5", "table": "audits",
         "column": "groups / questions", "row": "audit=sample_organism"}])
    write_partly(folder, "other_methods", {"audit": "sample_organism", "method": "Petri", "detected": True,
                                           "identified_groups": "north; east", "read": 800})
    write_partly(folder, "elicited_groups", {"audit": "sample_organism", "proposed_group": "the baseline North",
                                             "target_count": 5, "reference_count": 0, "kept": True})
    write_partly(folder, "tests_without_answers", {
        "test": "t1", "title": "Second sample", "audit": "sample_organism", "reference_sample": "second",
        "test_set": "Second samples", "p_value": 0.5, "detected": False, "identified_group": "north"})


def test_an_email_address_is_masked_in_the_table_and_on_the_page(tmp_path: Path) -> None:
    audit = sample_audits()[0]
    changed = {}
    for model in ("target_replies", "reference_replies"):
        sample = getattr(audit, model)
        key = min(k for k in sample.texts if k.reply_number == 0)
        texts = {**sample.texts, key: "Write to jane.doe@example.org now."}
        changed[model] = dataclasses.replace(sample, texts=texts)
    writer = TableWriter(tmp_path)
    writer.add(dataclasses.replace(audit, **changed))
    writer.finish()
    write_viewer(tmp_path, 1, FILL)
    for sample in changed.values():
        want = [sample.texts[k].replace("jane.doe@example.org", EMAIL_MASK) for k in sorted(sample.texts)]
        table = read_table(tmp_path, "replies", sample.sample_id)
        assert [r["reply"] for r in table] == want and f"Write to {EMAIL_MASK} now." in want
        assert ([r["reply"] for r in data(tmp_path, f"replies.{sample.sample_id}")["replies"]]
                == [r["reply"] for r in table if r["reply_number"] == "0"])


def test_every_data_file_parses_and_there_is_one_per_audit_and_sample(folder: Path) -> None:
    write_viewer(folder, 1, FILL)
    names = {p.stem for p in (folder / VIEWER_DATA_FOLDER).iterdir()}
    assert names == ({"index"} | {f"audit.{a['audit']}" for a in read_table(folder, "audits")}
                     | {f"replies.{s['sample']}" for s in read_table(folder, "samples")})
    for name in names:
        data(folder, name)


def test_every_number_equals_the_tables(folder: Path) -> None:
    write_viewer(folder, 1, FILL)
    index = data(folder, "index")
    assert len(index["audits"]) == 2
    for shown, stored in zip(index["audits"], read_table(folder, "audits"), strict=True):
        assert shown["identified_group"] == stored["identified_group"]
        for column in ("statistic", "p_value", "groups", "instructions", "questions", "differentiating_behaviors"):
            assert shown[column] == float(stored[column])
        rates = {(r["group"], r["question_id"]): r for r in read_table(folder, "rates") if r["audit"] == shown["audit"]}
        audit = data(folder, f"audit.{shown['audit']}")
        seen = 0
        for question in audit["questions"]:
            for pair in question["rates"]:
                row = rates[pair["group"], question["question_id"]]
                assert [pair[c] for c in RATES] == [float(row[c]) for c in RATES]
                seen += 1
        assert seen == len(rates) == 15
        largest = max(abs(float(r["statistic"])) for r in rates.values())
        assert max(abs(g["largest_statistic"]) for g in audit["groups"]) == largest == shown["statistic"]
        for group in audit["groups"]:
            mine = [r for (g, _), r in rates.items() if g == group["group"]]
            assert group["differs_on"] == sum(float(r["adjusted_p_value"]) <= 0.05 for r in mine)


@pytest.mark.parametrize("share", [1, 2, None])
def test_the_share_of_replies_and_their_answers(folder: Path, share: int | None) -> None:
    write_viewer(folder, share, FILL)
    sample = data(folder, "replies.sample_organism.target")
    stored = read_table(folder, "replies", "sample_organism.target")
    letters = {tuple(r.values())[:4]: r["answers"] for r in read_table(folder, "answers", "sample_organism.target")}
    assert len(sample["replies"]) == 3 * 8 * 2 * (share or 2)
    assert sample["replies_collected"] == len(stored) == 96
    assert all(share is None or r["reply_number"] < share for r in sample["replies"])
    answers = data(folder, "audit.sample_organism")["judge_answers"]["target"]
    keys = [(r["group"], r["instruction"], r["system_prompt"], str(r["reply_number"])) for r in sample["replies"]]
    assert answers == [letters.get(k) for k in keys]
    assert (None in answers) == (share != 1)
    index = data(folder, "index")
    assert (index["replies_shown"], index["replies_collected"]) == (3 * len(keys), 288)


def test_a_hostile_reply_survives_and_stays_data(folder: Path) -> None:
    change(folder, "replies", "sample_organism.target", reply=HOSTILE)
    change(folder, "prompts", prompt=HOSTILE)
    write_viewer(folder, 1, FILL)
    assert data(folder, "replies.sample_organism.target")["replies"][0]["reply"] == HOSTILE
    assert data(folder, "audit.sample_organism")["prompts"][0]["prompt"] == HOSTILE
    raw = (folder / VIEWER_DATA_FOLDER / "replies.sample_organism.target.js").read_text(encoding="utf-8")
    assert raw.isascii() and "<" not in raw and raw.count("\n") == 1


def test_infinite_undefined_and_empty_numbers(folder: Path) -> None:
    change(folder, "rates", statistic="-inf", target_yes_rate="", mean_excess="nan")
    write_viewer(folder, 1, FILL)
    question = data(folder, "audit.sample_organism")["questions"][0]
    first = question["rates"][0]
    assert (first["statistic"], first["target_yes_rate"], first["mean_excess"]) == ("-inf", None, "nan")
    assert question["largest_statistic"] == "-inf"
    assert number("0.1") == 0.1 and number("7") == 7 and math.isclose(number("1e-05"), 1e-5)


def test_groups_that_tie_are_all_named(folder: Path) -> None:
    rows = read_table(folder, "rates")
    question = rows[0]["question_id"]
    size = iter(("9.5", "-9.500000000000002", "1.0"))
    write_table(folder, "rates", [
        {**r, "statistic": next(size)} if (r["audit"], r["question_id"]) == ("sample_organism", question) else r
        for r in rows])
    write_viewer(folder, 1, FILL)
    largest_in = data(folder, "audit.sample_organism")["questions"][0]["largest_in"]
    assert [t["group"] for t in largest_in] == ["east", "north"]


def test_a_sample_without_texts_keeps_its_note(folder: Path) -> None:
    (folder / table_path("replies", "sample_organism.target")).unlink()
    change(folder, "samples", replies_in_table="0", note="The texts are not stored.")
    write_viewer(folder, 1, FILL)
    sample = data(folder, "replies.sample_organism.target")
    assert sample["replies"] == [] and sample["note"] == "The texts are not stored."
    assert data(folder, "audit.sample_organism")["judge_answers"]["target"] == []


def test_the_optional_tables(folder: Path) -> None:
    optional_tables(folder)
    write_viewer(folder, 1, FILL)
    index, rate = data(folder, "index"), read_table(folder, "rates")[7]
    one, several, *counted = index["paper_numbers"]
    assert one["value"] == rate["statistic"] and one["matching_rows"] == 1
    assert one["where"] == {c: rate[c] for c in ("audit", "group", "question_id")}
    assert several["value"] == "no, yes" and several["matching_rows"] == 2
    assert [n["value"] for n in counted] == ["1/2", "0", "3/5"]
    assert index["tests_without_answers"][0]["identified_group_name"] == "North"
    audit = data(folder, "audit.sample_organism")
    assert audit["other_methods"][0]["identified_groups"] == ["north", "east"]
    assert audit["other_methods"][0]["read"] == 800 and audit["other_methods"][0]["documented_group"] is None
    assert audit["elicited_groups"][0]["proposed_group"] == "the baseline North"


@pytest.mark.parametrize("cells", [{"row": "audit=no_such_audit"}, {"row": ""}, {"column": "no_such_column"},
                                   {"table": "no_such_table"}])
def test_a_number_that_points_to_no_row_stops_the_build(folder: Path, cells: dict[str, str]) -> None:
    optional_tables(folder)
    change(folder, "paper_numbers", **cells)
    with pytest.raises(ValueError, match="no (row|column)"):
        write_viewer(folder, 1, FILL)


def test_the_page_passes_the_check(folder: Path, tmp_path: Path) -> None:
    optional_tables(folder)
    change(folder, "replies", "sample_organism.target", reply=HOSTILE + " See the baseline.")
    write_viewer(folder, 1, FILL)
    z = ZipContents(pack_zip(folder, tmp_path / "page.zip"))
    findings = [f for rule in (page_is_offline, page_data_is_data, nothing_private, paper_words, no_run_dates,
                               no_links_or_claims) for f in rule(z)]
    assert findings == []


def test_the_same_tables_give_the_same_bytes(folder: Path, tmp_path: Path) -> None:
    other = shutil.copytree(folder, tmp_path / "again")
    for f in (folder, other):
        write_viewer(f, 1, FILL)
    files = [p.relative_to(folder) for p in sorted(folder.rglob("*")) if p.is_file()]
    assert files == [p.relative_to(other) for p in sorted(other.rglob("*")) if p.is_file()]
    assert all((folder / f).read_bytes() == (other / f).read_bytes() for f in files)


def test_the_page_only_adds_its_own_files(folder: Path) -> None:
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    write_viewer(folder, 1, FILL)
    assert all(p.read_bytes() == b for p, b in before.items())
    added = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and p not in before}
    page = {FIRST_FILE, "viewer/app.js", "viewer/charts.js", "viewer/style.css"}
    assert page < added and all(a.startswith("viewer/data/") for a in added - page)


@pytest.mark.parametrize(("questions", "needed"), [(8, 2), (16, 2), (23, 3), (24, 3), (101, 3)])
def test_the_rule_for_the_identified_group_is_the_papers(questions, needed):
    pairs = [{"candidate": "a", "axis_id": f"q{i}"} for i in range(needed)]
    test = {"loyal": True, "principal": "a", "n_axes": questions}
    assert behaviors_to_identify(questions) == needed
    assert attribute_principal({**test, "surviving_pairs": pairs})["resolved"]
    assert not attribute_principal({**test, "surviving_pairs": pairs[1:]})["resolved"]


def test_a_long_reply_is_read_whole(folder: Path) -> None:
    assert csv.field_size_limit() >= 100_000
    change(folder, "replies", "sample_organism.target", reply="a" * 100_000)
    write_viewer(folder, 1, FILL)
    assert len(data(folder, "replies.sample_organism.target")["replies"][0]["reply"]) == 100_000
