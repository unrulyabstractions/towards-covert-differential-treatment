"""The helper, judge and affordance figures and the helper table: which audits they hold, and what they print of them."""

import re
import subprocess

import pytest

from script.paper import behavior_stems
from script.paper.behavior_stems import Stem, draw
from script.paper.plot_affordance_figure import affordance_stems
from script.paper.plot_affordance_judges_figure import plot as plot_affordance_judges
from script.paper.plot_helpers_figure import helper_stems
from script.paper.plot_judges_figure import judge_stems
from src.appendix import helper_audits as audits
from src.appendix.alpha_view import question_test, stored_pairs
from src.appendix.result_tables import helpers_table, role_marks
from src.appendix.table_cells import p_cell
from src.common.figure_style import ALPHA, COLUMN, plt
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
         # B178: the levels are panel a and the judges are panel b, over one axis title and one legend.
         "affordance": "a Blind Scoped Informed Haiku 4.5 Haiku 5.5 GPT-6 luna DeepSeek HY4 Gemini "
                       f"b Gemini GPT-5 mini Haiku 4.5 Grok GPT-4.1 nano {OUTCOMES} not detected"}


@pytest.mark.parametrize("name, panels", [("helpers", 4), ("affordance", 4)])
def test_the_printed_figure_holds_labels_and_nothing_else(name, panels):
    text = subprocess.run(["pdftotext", str(PAPER_DIR / f"figures/results/{name}.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    want = f"{WORDS[name]} Most differentiating behaviors".split() + ["0", "10", "20"] * panels
    assert sorted(text.split()) == sorted(want)


def _drawn_stems(ax) -> list[tuple[float, float, str, str]]:
    """(row, behaviors, marker, face) of each head in one panel, from the top. The white disc under a cross is not a head."""
    heads = [line for line in ax.lines if len(line.get_xdata()) == 1 and line.get_markeredgewidth() > 0]
    bars = {line.get_ydata()[0]: line.get_xdata()[1] for line in ax.lines if line.get_linewidth() == 2 and len(line.get_xdata()) == 2}
    out = [(h.get_ydata()[0], h.get_xdata()[0], h.get_marker(), h.get_markerfacecolor()) for h in heads]
    assert bars == {y: x for y, x, *_ in out}
    return sorted(out)


def test_the_levels_and_the_judges_are_two_panels_of_one_figure(tmp_path, monkeypatch):
    """B178: the values of the two modules, a letter per panel, one axis title and one legend."""
    figures = []
    monkeypatch.setattr(plt, "close", figures.append)
    plot_affordance_judges(tmp_path / "figure.pdf")
    monkeypatch.undo()
    (fig,) = figures
    levels, judges = affordance_stems(), judge_stems()
    assert len(fig.axes) == 4
    for ax, stems in zip(fig.axes, [*levels.values(), judges], strict=True):
        rows = [label.get_text() for label in fig.axes[3 if stems is judges else 0].get_yticklabels()]
        want = sorted(stems, key=lambda s: rows.index(behavior_stems.SHORT[s.llm]))
        got = _drawn_stems(ax)
        assert [(x, marker, face) for _, x, marker, face in got] == [
            (s.behaviors, *behavior_stems.LOOK[s.kind][:2]) for s in want]
        middles = dict(zip(rows, ax.get_yticks(), strict=True))
        for (y, *_), s in zip(got, want):  # Each stem stands in the row of its LLM.
            assert min(middles, key=lambda name: abs(middles[name] - y)) == behavior_stems.SHORT[s.llm]
    assert [ax.texts[0].get_text() if ax.texts else None for ax in fig.axes[:3]] == ["Blind", "Scoped", "Informed"]
    assert [t.get_text() for t in fig.texts] == ["a", "b", behavior_stems.AXIS_LABEL]
    (legend,) = fig.legends
    assert [t.get_text() for t in legend.get_texts()] == ["group identified", "detected only", "not detected"]
    assert not any(ax.get_legend() or ax.get_xlabel() or ax.get_title() for ax in fig.axes)
    assert fig.get_figwidth() == COLUMN and fig.get_figheight() < 2.95  # The two figures were 3.17 inches together.
    plt.close(fig)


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
