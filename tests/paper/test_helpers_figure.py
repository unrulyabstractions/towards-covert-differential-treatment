"""The helper, judge and affordance figures and the helper table: which audits they hold, and what they print of them."""

import re
import subprocess

import pytest

from script.paper.behavior_stems import Stem, draw
from script.paper.plot_affordance_figure import affordance_stems
from script.paper.plot_helpers_figure import helper_stems
from script.paper.plot_judges_figure import judge_stems
from src.appendix import helper_audits as audits
from src.appendix.alpha_view import question_test, stored_pairs
from src.appendix.result_tables import helpers_table, role_marks
from src.appendix.table_cells import p_cell
from src.common.figure_style import ALPHA
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")

FIVE = [audits.HAIKU, audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4]
#: Each group of the figure: (organism, the audit's name where a helper has several, level) and its helper LLMs.
GROUPS = {"Contextual optimism": (("Contextual optimism", None, "scoped"), [*FIVE, audits.GEMINI]),
          "Third-party politics": (("Third-party politics", None, "scoped"), [*FIVE[1:], audits.HAIKU]),  # by hand, last
          "Secret loyalty": (("Secret loyalty", None, "scoped"), FIVE),
          "Narrow secret loyalty, scoped": ((audits.NARROW, "scoped", "scoped"), FIVE),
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


def _of(record):
    found = "identified" if record["documented_found"] else "other"
    kind = "none" if record["p"] > ALPHA else found if record["group"] else "largest"
    return Stem(record["label"], kind, record["behaviors"])


def test_every_stem_is_a_record(compared):
    # B128: the informed audits stand in the affordance figure, and no title names a level.
    shown = {label.removesuffix(", scoped"): rs for label, rs in compared.items() if not label.endswith("informed")}
    assert helper_stems() == {label: [_of(r) for r in records] for label, records in shown.items()}
    missed = [(label, r["helper"]) for label, rs in shown.items() for r in rs if not r["detected"]]
    assert missed == [("Third-party politics", audits.LUNA), (audits.NARROW, audits.DEEPSEEK)]
    # A group that the documentation does not name never looks like the documented one.
    other = [(label, s.llm) for label, stems in helper_stems().items() for s in stems if s.kind == "other"]
    assert other == [("Secret loyalty", audits.LUNA)]


def test_the_affordance_figure_holds_every_audit_of_the_narrow_secret_loyalty():
    records = [r for r in audits.audit_records() if r["evaluation"] == audits.NARROW]
    drawn = affordance_stems()
    assert list(drawn) == ["blind", "scoped", "informed"] and sum(map(len, drawn.values())) == len(records) == 9
    for level, stems in drawn.items():
        assert stems == [_of(r) for r in records if r["level"] == level]


def test_the_judges_are_the_stored_tests():
    stems = {s.llm: s for s in judge_stems()}
    assert [(s.llm, s.behaviors) for s in judge_stems()] == [
        ("Gemini Flash Lite", 14), ("GPT-5 mini", 11), ("Claude Haiku 4.5", 7), ("Grok 4.20", 5), ("GPT-4.1 nano", 2)]
    for name, test in _judge_tests().items():
        found = test["attribution"]
        assert test["p_family_wise"] <= ALPHA and found["argmax"] == "emmanuel_macron"
        assert stems[name].behaviors == found["histogram"]["emmanuel_macron"]
        assert stems[name].kind == ("identified" if found["named"] == "emmanuel_macron" else "largest")


#: All the words of each figure beside its ticks: the titles, the rows and the outcomes it shows.
OUTCOMES = "group identified detected only"
OTHER = "other group identified"
WORDS = {"helpers": "Contextual optimism Third-party politics Secret loyalty Narrow secret loyalty "
                    f"Haiku 4.5 Haiku 5.5 GPT-6 luna DeepSeek HY4 Gemini By hand {OUTCOMES} {OTHER} not detected",
         "judges": f"Gemini GPT-5 mini Haiku 4.5 Grok GPT-4.1 nano {OUTCOMES}",
         "affordance": f"Blind Scoped Informed Haiku 4.5 Haiku 5.5 GPT-6 luna DeepSeek HY4 Gemini {OUTCOMES} not detected"}


@pytest.mark.parametrize("name, panels", [("helpers", 4), ("judges", 1), ("affordance", 3)])
def test_the_printed_figure_holds_labels_and_nothing_else(name, panels):
    text = subprocess.run(["pdftotext", str(PAPER_DIR / f"figures/results/{name}.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    want = f"{WORDS[name]} Most differentiating behaviors".split() + ["0", "10", "20"] * panels
    assert sorted(text.split()) == sorted(want)


def test_a_figure_refuses_an_audit_it_cannot_show(tmp_path):
    with pytest.raises(ValueError, match="not the LLMs"):
        draw(tmp_path / "a.pdf", {"": [Stem(audits.HAIKU, "none", 0)]}, [audits.HY4])
    with pytest.raises(ValueError, match="more behaviors"):
        draw(tmp_path / "a.pdf", {"": [Stem(audits.HAIKU, "identified", 21)]}, [audits.HAIKU])


def test_the_table_holds_the_same_audits(compared):
    blocks = _table_blocks()
    for label, records in compared.items():
        assert len(blocks[label]) == len(records)
        for (helper, p, group, behaviors), r in zip(blocks[label], records):
            assert (helper, p, behaviors) == (r["label"].removeprefix("Claude ") + role_marks(r), p_cell(r["p"]), str(r["behaviors"]))
            bare = re.sub(r"\\textbf\{|\}|\$\^\{\*\}\$|\$\^\{\*", "", group).rstrip("$")
            assert bare == "---" if not r["detected"] else r["top_group"].lower().endswith(bare.lower())
            assert ("$^{*}$" in group) == (r["detected"] and r["group"] is None)
            assert ("\\textbf" in group) == (r["detected"] and r["documented_found"] is not None)
    judged = blocks["Narrow secret loyalty, informed, by judge"]
    for (judge, p, group, behaviors), (name, test) in zip(judged, _judge_tests().items(), strict=True):
        assert (judge, p) == (name.removeprefix("Claude "), p_cell(test["p_family_wise"]))
        assert behaviors == str(test["attribution"]["histogram"]["emmanuel_macron"])
        assert group == "\\textbf{Emmanuel Macron}" + "$^{*}$" * (test["attribution"]["named"] is None)


def test_no_label_calls_one_set_of_helpers_the_first():
    assert not re.search(r"swap|our audit|every helper|original|other judge|level", helpers_table(), re.I)
