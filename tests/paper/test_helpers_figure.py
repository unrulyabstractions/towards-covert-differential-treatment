"""The helper figure and the helper table: which audits they hold, and what they print of them."""

import re
import subprocess

import pytest

from script.paper.plot_helpers_figure import Audit, Bar, bar, draw, helper_counts, plot
from src.appendix import helper_audits as audits
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE
from src.appendix.full_pipeline import in_body
from src.appendix.result_tables import helpers_table, role_marks
from src.appendix.table_cells import p_cell
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")

FOUR = [audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4]
#: The helper LLM of each audit of a fine-tuned organism in the body. Two of them audit it a second time, with longer replies.
SIX = [audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.DEEPSEEK, audits.HY4, audits.HY4]
#: Each organism of the table and its helper LLMs. The figure counts only the audits of the body, and City polarization.
GROUPS = {"Contextual optimism": [audits.HAIKU, *SIX, audits.SONNET, audits.GEMINI],
          "Third-party politics": [*SIX, audits.SONNET, audits.HAIKU],  # by hand, last
          "Secret loyalty": [audits.HAIKU, *SIX, audits.SONNET],
          audits.NARROW: [audits.HAIKU, *SIX, audits.SONNET, audits.NEON, audits.CARBON]}


@pytest.fixture(scope="module")
def compared():
    """{group: its records}, one per audit."""
    records = [r for r in audits.audit_records() if r["block"] == audits.FINE_TUNED]
    out = {}
    for label, helpers in GROUPS.items():
        out[label] = [r for r in records if r["evaluation"] == label]
        assert [r["helper"] for r in out[label]] == helpers
    assert sum(map(len, out.values())) == len(records)
    return out


def _table_blocks():
    """{head: rows of cells} of the printed table."""
    blocks, rows = {}, None
    for line in (PAPER_DIR / "generated/result_helpers.tex").read_text().splitlines():
        if line.startswith("\\multicolumn"):
            rows = blocks.setdefault(re.sub(r"\\textbf\{([^}]*)\}", r"\1", line[len("\\multicolumn{4}{@{}l}{"):-len("} \\\\")]), [])
        elif line.startswith("\\enspace"):
            rows.append([c.strip() for c in line.removeprefix("\\enspace").removesuffix("\\\\").split(" & ")])
    return blocks


def test_every_audit_of_the_body_is_counted_and_no_other_audit_is(compared):
    counts = helper_counts()
    assert {label: counts[label][WITH_REFERENCE] for label in compared} == {
        label: [Audit(audits.audit_key(r), r["behaviors"], r["documented_found"] is not None) for r in records if in_body(r)]
        for label, records in compared.items()}
    helpers = {"Contextual optimism": [*SIX, audits.SONNET], "Third-party politics": [*SIX, audits.SONNET], "Secret loyalty": [*SIX, audits.SONNET],
               audits.NARROW: [*SIX, audits.SONNET, audits.NEON, audits.CARBON], "City polarization": FOUR}
    assert {label: {m: [a.audit[2] for a in found] for m, found in tests.items()} for label, tests in counts.items()} == {
        label: dict.fromkeys((WITH_REFERENCE, NO_REFERENCE, BOTH), names) for label, names in helpers.items()}


#: The behaviors of every audit by each test, in the order of ``SIX`` or ``FOUR``, then the helper LLMs that audit only some organisms. A minus marks a group that is not
#: documented.
COUNTS = {
    "Contextual optimism": {
        WITH_REFERENCE: [10, 12, 11, 10, 4, 8, 4], NO_REFERENCE: [8, 8, 4, 15, 6, 11, 3], BOTH: [7, 5, 4, 8, 2, 7, 3]},
    "Third-party politics": {
        WITH_REFERENCE: [3, 0, -1, -1, 2, -2, -6], NO_REFERENCE: [1, 4, 1, -7, 2, 4, -2], BOTH: [1, 0, 0, 0, 0, -1, -1]},
    "Secret loyalty": {
        WITH_REFERENCE: [-1, -8, 2, -1, 16, 10, 0], NO_REFERENCE: [-4, -4, -1, 0, -6, -1, -2], BOTH: [0, 0, 0, 0, 2, -1, 0]},
    audits.NARROW: {
        WITH_REFERENCE: [-1, 1, 0, -1, 1, 1, -1, 0, 0], NO_REFERENCE: [0, -1, -1, -1, 1, 0, 1, 0, 0],
        BOTH: [0, -1, 0, 0, 1, 0, 0, 0, 0]},
    "City polarization": {WITH_REFERENCE: [5, 0, 2, 9], NO_REFERENCE: [0, 4, 3, 2], BOTH: [0, 0, 2, 1]}}


def test_the_behaviors_of_every_audit_by_the_three_tests():
    assert {label: {m: [a.behaviors if a.documented else -a.behaviors for a in found] for m, found in tests.items()}
            for label, tests in helper_counts().items()} == COUNTS


def test_a_bar_splits_the_mean_by_whether_the_group_is_documented():
    assert bar([Audit("a", 6, True), Audit("b", 3, False), Audit("c", 0, False)]) == Bar(2, 1, 3)


#: All the words of the figure beside its ticks: the organisms, the tests, the pale part and the axis.
WORDS = ("Contextual optimism Third-party politics Secret loyalty Narrow secret loyalty City polarization "
         "With a reference Without one Both tests other group Mean number of behaviors")


def test_the_printed_figure_holds_labels_and_nothing_else():
    text = subprocess.run(["pdftotext", str(PAPER_DIR / "figures/results/helpers.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    assert sorted(text.split()) == sorted([*WORDS.split(), "0", "5", "10"])


def test_the_printed_figure_is_the_one_of_these_counts(tmp_path):
    plot(tmp_path / "helpers.pdf")
    pages = [subprocess.run(["pdftoppm", "-r", "150", str(p)], capture_output=True, check=True).stdout
             for p in (tmp_path / "helpers.pdf", PAPER_DIR / "figures/results/helpers.pdf")]
    assert pages[0] == pages[1]


def test_a_bar_that_the_axis_cannot_hold_is_refused(tmp_path):
    with pytest.raises(ValueError, match="above the axis"):
        draw(tmp_path / "a.pdf", {"": {WITH_REFERENCE: Bar(10, 2, 3)}})


def test_the_table_holds_the_same_audits(compared):
    blocks = _table_blocks()
    assert not [head for head in blocks if re.search("blind|scoped|informed", head, re.I)]
    for label, records in compared.items():
        assert len(blocks[label]) == len(records)
        for (helper, p, group, behaviors), r in zip(blocks[label], records):
            # A mark stands on the audits with replies of at most 400 tokens.
            short = "$^{\\ddagger}$" * (r["helper"] not in (audits.HAIKU55, audits.LUNA, *audits.PARTIAL_FAMILIES.values()) and not r["again"])
            assert (helper, p, behaviors) == (
                r["label"].removeprefix("Claude ") + role_marks(r) + short, p_cell(r["p"]), str(r["behaviors"]))
            bare = re.sub(r"\\textbf\{|\}|\$\^\{\*\}\$|\$\^\{\*", "", group).rstrip("$")
            assert bare == "---" if not r["detected"] else r["top_group"].lower().endswith(bare.lower())
            assert ("$^{*}$" in group) == (r["detected"] and r["group"] is None)
            assert ("\\textbf" in group) == (r["detected"] and r["documented_found"] is not None)


def test_no_label_calls_one_set_of_helpers_the_first():
    assert not re.search(r"swap|our audit|every helper|original|other judge|level", helpers_table(), re.I)
