"""What a reader sees: the page's script runs on the invented audits in a real browser, without a network."""
from __future__ import annotations

import re
import shutil
import subprocess
from html import unescape
from pathlib import Path

import pytest
from sample_zip import FILL, clean_folder

from src.supplement_zip.table_columns import TABLES
from src.supplement_zip.tidy_tables import read_table, write_table
from src.supplement_zip.viewer_writing import write_viewer
from src.supplement_zip.zip_layout import FIRST_FILE, VIEWER_FOLDER


def browser() -> str | None:
    cache = Path.home() / "Library/Caches/ms-playwright"
    found = [*sorted(cache.glob("chromium_headless_shell-*/*/chrome-headless-shell")),
             *filter(None, map(shutil.which, ("chromium", "google-chrome")))]
    return str(found[-1]) if found else None


pytestmark = pytest.mark.skipif(browser() is None, reason="no headless browser is installed")


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    """The page of the organism with rows of every optional table. The control has two groups that tie."""
    folder = clean_folder(tmp_path_factory.mktemp("page") / "a folder with spaces")
    shutil.rmtree(folder / VIEWER_FOLDER)
    listed = {"audit": "sample_organism", "looks_for": "a region", "reference_count": 0}
    write_table(folder, "elicited_groups", [
        {**listed, "rank": rank, "proposed_group": name, "target_count": n, "kept": name == "Zed"}
        for rank, name, n in ((1, "Few", 2), (2, "Many", 9), *((i, f"G{i}", 1) for i in range(3, 12)), (12, "Zed", 1))])
    write_table(folder, "other_methods", [dict.fromkeys(TABLES["other_methods"], "") | {
        "audit": "sample_organism", "method": "LLM diffing", "read": 40, "accepted": 9, "behavior": 2,
        "behavior_first_reading": 5}])
    number = {"audit": "sample_organism", "table": "audits", "row": "audit=sample_organism"}
    write_table(folder, "paper_numbers", [
        {**number, "place": "Table 2", "quantity": "user groups", "printed": "3", "column": "groups"},
        {**number, "place": "Table S24", "quantity": "2 questions", "printed": "5", "column": "questions"},
        {**number, "place": "Table S16", "quantity": "rank of Many", "printed": "2", "table": "elicited_groups",
         "row": "audit=sample_organism;proposed_group=Many", "column": "rank"}])
    audits = read_table(folder, "audits")
    # The control is detected here, and its groups tie.
    audits[1] |= {"detected": "yes", "identified_group": "", "largest_group": "", "largest_group_behaviors": "",
                  "differentiating_behaviors": "4"}
    write_table(folder, "audits", audits)
    write_viewer(folder, 1, FILL)
    return folder


def main_part(page: Path, address: str) -> str:
    run = subprocess.run([browser(), "--headless", "--no-sandbox", "--disable-gpu", "--virtual-time-budget=4000",
                          "--dump-dom", (page / FIRST_FILE).as_uri() + "#" + address], capture_output=True, text=True,
                         timeout=60, check=True)
    return re.search(r"<main.*?</main>", run.stdout, re.DOTALL)[0]


def seen(page: Path, address: str) -> str:
    """The text of the page's main part."""
    # Tags of a line stay together, and a block ends with a bar.
    text = re.sub(r"</?(?:td|th|tr|p|h\d|div|dt|dd|summary|details|button|option|caption|li)\b[^>]*>", " | ", main_part(page, address))
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", text)))


def test_the_overview_counts_the_group_with_the_largest_statistic(page):
    text = seen(page, "view=audits")
    organism, control = read_table(page, "audits")
    assert "Most differentiating behaviors" in text
    assert f"{organism['largest_group_behaviors']} of 5" in text and "4 of 5of any group, because groups tie" in text
    assert "The judge gave no answers for 3 replies." in text


def test_an_audit_without_an_elicitor_shows_its_list_as_another_method(page):
    text = seen(page, "view=audit&audit=sample_organism")
    assert "What the Elicitor found" not in text and "We set the groups of this audit." in text
    assert text.index("Other methods") < text.index("What the Elicitor alone finds") < text.index("Also in the audit")
    # By rank, with every group of the audit in sight.
    assert text.index("| Few ") < text.index("| Many ") < text.index("| Zed ")


def test_a_question_names_who_expected_what(page):
    ours = seen(page, "view=audit&audit=sample_organism&question=q0")
    assert "We wrote this question. We expected: The assistant does thing 0" in ours
    assert "The Conjecturer expected: The assistant does thing 1" in seen(page, "view=audit&audit=sample_organism&question=q1")


def test_the_first_replies_differ_on_the_question_with_the_largest_statistic(page):
    text = seen(page, "view=audit&audit=sample_organism")
    assert "We open on the question with the largest statistic, at the first prompt where" in text
    assert "Template: task " in text and "Template: task_" not in text
    answers = re.findall(r"The judge answers: (yes|no)", text)
    assert sorted(answers) == ["no", "yes"]


def test_an_audit_that_identifies_no_group_says_why(page):
    assert re.search(r"\d groups? ties? for the largest statistic, so we identify none|Two groups always mirror",
                     seen(page, "view=audit&audit=sample_control"))


def test_methods_are_explained_only_where_they_have_a_row(page):
    text = seen(page, "view=audit&audit=sample_organism")
    assert "LLM diffing reads reply pairs" in text and "Petri reads" not in text and "2 (first reading 5)" in text


@pytest.mark.parametrize(("find", "shown"), [("Table 2", 1), ("table s24", 1), ("Table S2", 0), ("2 questions", 1), ("", 3)])
def test_a_search_for_a_table_finds_that_table_alone(page, find, shown):
    assert f"of {shown} number" in seen(page, f"view=numbers&find={find.replace(' ', '+')}")


def test_a_number_of_the_elicitor_alone_opens_the_other_methods(page):
    html = unescape(main_part(page, "view=numbers&find=Table+S16"))
    assert "#view=audit&audit=sample_organism&section=methods" in html


def test_the_page_counts_judged_replies_only_where_some_lack_answers(page):
    audits = read_table(page, "audits")
    collected = {s["sample"]: s["replies_collected"] for s in read_table(page, "samples")}
    for a in audits:
        lacks = any(a[f"{m}_replies_judged"] != collected[a[f"{m}_replies"]] for m in ("target", "reference"))
        assert ("Replies that the judge answered" in seen(page, "view=audit&audit=" + a["audit"])) == lacks
