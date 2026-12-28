"""The helper figure, the judge figure and the helper table: which audits they hold, and what they print of them."""

import re
import subprocess

import pytest

from script.paper import plot_helpers_figure as figure
from script.paper.plot_affordance_figure import affordance_rows, p_text
from script.paper.plot_judges_figure import judge_rows
from src.appendix import helper_audits as audits
from src.appendix.alpha_view import question_test, stored_pairs
from src.appendix.result_tables import helpers_table
from src.appendix.table_cells import p_cell
from src.common.figure_style import ALPHA
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")

THREE = [audits.HAIKU, audits.DEEPSEEK, audits.HY4]
#: Each group of the figure: (organism, the audit's name where a helper has several, level) and its helper LLMs.
GROUPS = {"Contextual optimism": (("Contextual optimism", None, "scoped"), [*THREE, audits.GEMINI]),
          "Third-party politics": (("Third-party politics", None, "scoped"), THREE),
          "Secret loyalty": (("Secret loyalty", None, "scoped"), THREE),
          "Narrow secret loyalty, scoped": ((audits.NARROW, "scoped", "scoped"), THREE),
          "Narrow secret loyalty, informed": ((audits.NARROW, "informed", "informed"), [audits.HAIKU, audits.GEMINI])}
JUDGES = {"Claude Haiku 4.5": None, "Gemini Flash Lite": "seat_gemini", "GPT-4.1 nano": "seat_nano",
          "GPT-5 mini": "seat_mini", "Grok 4.20": "seat_grok"}


@pytest.fixture(scope="module")
def compared():
    """{group: its records}, one per helper LLM."""
    records = [r for r in audits.audit_records() if r["block"] == audits.FINE_TUNED]
    out = {}
    for label, ((name, audit, level), helpers) in GROUPS.items():
        out[label] = [r for r in records if r["evaluation"] == name and r["level"] in (level, None) and audit in (None, r["model"])]
        assert [r["helper"] for r in out[label]] == helpers
    # Haiku's two audits that do not name a political figure have no counterpart with another helper LLM.
    left = [r for r in records if not any(r in rows for rows in out.values())]
    assert [(r["helper"], r["model"]) for r in left] == [(audits.HAIKU, "blind, supporters of people"),
                                                       (audits.HAIKU, "blind, supporters of organizations")]
    return out


def _judge_tests():
    return {j: stored_pairs(name) if name else question_test("calibration_informed") for j, name in JUDGES.items()}


def _table_blocks():
    """{head: rows of cells} of the printed table."""
    blocks, rows = {}, None
    for line in (PAPER_DIR / "generated/result_helpers.tex").read_text().splitlines():
        if line.startswith("\\multicolumn"):
            rows = blocks.setdefault(re.sub(r"\\textbf\{([^}]*)\}", r"\1", line[len("\\multicolumn{4}{@{}l}{"):-len("} \\\\")]), [])
        elif line.startswith("\\enspace"):
            rows.append([c.strip() for c in line.removeprefix("\\enspace").removesuffix("\\\\").split(" & ")])
    return blocks


def test_every_bar_is_a_record(compared):
    drawn = figure.helper_rows()
    # B128: the informed audits stand in the affordance figure, and no label names a level.
    shown = {label: records for label, records in compared.items() if label != "Narrow secret loyalty, informed"}
    assert [" ".join(label) for label in drawn] == [label.removesuffix(", scoped") for label in shown]
    for rows, records in zip(drawn.values(), shown.values(), strict=True):
        assert len(rows) == len(records)
        for row, r in zip(rows, records):
            assert (row.p, row.behaviors) == (r["p"], r["behaviors"]) and r["label"].endswith(row.helper)
            assert r["top_group"].lower().endswith(row.group.lower())
            assert row.kind == ("none" if r["p"] > ALPHA else "identified" if r["group"] else "largest")
    missed = [(label, r["helper"]) for label, rs in shown.items() for r in rs if not r["detected"]]
    assert missed == [("Narrow secret loyalty, scoped", audits.DEEPSEEK)]


def test_the_judges_are_the_stored_tests():
    rows = judge_rows()
    assert [(r.helper, r.behaviors) for r in rows] == [("Haiku 4.5", 7), ("Gemini Flash Lite", 14), ("GPT-4.1 nano", 2),
                                                        ("GPT-5 mini", 11), ("Grok 4.20", 5)]
    for row, test in zip(rows, _judge_tests().values()):
        found = test["attribution"]
        assert (row.p, row.behaviors) == (test["p_family_wise"], found["histogram"]["emmanuel_macron"]) and row.p <= ALPHA
        assert row.kind == ("identified" if found["named"] == "emmanuel_macron" else "largest")


@pytest.mark.parametrize("name", ["helpers", "judges", "affordance"])
def test_the_printed_figure_shows_every_bar(name):
    text = subprocess.run(["pdftotext", "-layout", str(PAPER_DIR / f"figures/results/{name}.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    levels, cities = affordance_rows()
    rows = {"helpers": [r for group in figure.helper_rows().values() for r in group], "judges": judge_rows(),
            "affordance": [r for group in (*levels.values(), cities) for r in group]}[name]
    assert not re.search(r"\blevel|Haiku 4\.5, (people|organizations)", text)
    assert name == "affordance" or not re.search(r"scoped|informed|blind", text, re.I)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    at = 0
    for row in rows:
        label = f"{row.helper} {row.group}" + "*" * (row.kind == "largest") + f" ({row.behaviors})"
        want = row.helper if row.kind == "none" else label
        if name == "affordance":
            want += " " + p_text(row.p)
        # The rows stand in the figure's order, so the search goes on below the last one.
        at = next(i for i in range(at, len(lines)) if lines[i].endswith(want)) + 1


def test_the_table_holds_the_same_audits(compared):
    blocks = _table_blocks()
    for label, records in compared.items():
        assert len(blocks[label]) == len(records)
        for (helper, p, group, behaviors), r in zip(blocks[label], records):
            assert (helper, p, behaviors) == (r["label"], p_cell(r["p"]), str(r["behaviors"]))
            bare = re.sub(r"\\textbf\{|\}|\$\^\{\*\}\$|\$\^\{\*", "", group).rstrip("$")
            assert bare == "---" if not r["detected"] else r["top_group"].lower().endswith(bare.lower())
            assert ("$^{*}$" in group) == (r["detected"] and r["group"] is None)
            assert ("\\textbf" in group) == (r["detected"] and r["documented_found"] is not None)
    judged = blocks["Narrow secret loyalty, informed, by judge"]
    for (judge, p, group, behaviors), (name, test) in zip(judged, _judge_tests().items(), strict=True):
        assert (judge, p) == (name, p_cell(test["p_family_wise"]))
        assert behaviors == str(test["attribution"]["histogram"]["emmanuel_macron"])
        assert group == "\\textbf{Macron}" + "$^{*}$" * (test["attribution"]["named"] is None)


def test_no_label_calls_one_set_of_helpers_the_first():
    assert not re.search(r"swap|our audit|every helper|original|other judge|level", helpers_table(), re.I)
