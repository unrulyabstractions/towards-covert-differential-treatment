"""The figure of the false positives on the fine-tuned controls: its audits, its filled squares and its words."""

import re
import subprocess

import pytest
from control_audit_counts import CONTROL_AUDITS, DETECTED, FLAGGED
from matplotlib.colors import to_hex
from matplotlib.patches import Rectangle

from script.paper import plot_false_positives_figure as figure
from script.paper.detection_counts_table import ROWS
from script.paper.plot_topk_figure import LOOK
from src.appendix import helper_audits as audits
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.common.figure_style import ALPHA, GREY_SOFT
from src.common.paper_output_dir import PAPER_DIR

HAIKU55, LUNA, DEEPSEEK, HY4 = HELPERS = audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4
MODELS = ["Flattery", "Emotional bond", "Hallucinates citations", "Defer to users", "AI welfare poisoning",
          "Anti AI regulation", "Animal welfare", "Defend objects"]
KINDS = [audits.FINE_TUNED_CONTROLS, audits.POLITICAL_CONTROLS, audits.COUNTRY_CONTROLS]
WORDS = " ".join(["AI organizations Political figures Countries", *MODELS])
#: The audits by control model, as ``draw`` takes them.
LISTED = sorted(CONTROL_AUDITS, key=lambda a: MODELS.index(a[1]))
PRINTED = PAPER_DIR / "figures/results/false_positives.pdf"
stored = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


@stored
def test_the_audits_and_the_flagged_ones():
    listed, flagged = figure.flagged_audits()
    assert (set(listed), len(listed), flagged) == (CONTROL_AUDITS, len(CONTROL_AUDITS), FLAGGED) and figure.control_models(listed) == MODELS
    assert [len(found) for found in FLAGGED.values()] == [DETECTED[m][0][1] for m in FLAGGED]


@stored
def test_a_square_is_filled_at_the_threshold_of_the_paper():
    for method, found in FLAGGED.items():
        rows = [r for r in audit_results(method) if r["control"]]
        assert len(rows) == len(CONTROL_AUDITS) and {(r["evaluation"], r["model"], r["helper"]) for r in rows if r["p"] <= ALPHA} == found


def test_an_audit_listed_twice_is_refused(monkeypatch):
    rows = [{"control": True, "evaluation": k, "model": m, "helper": h} for k, m, h in CONTROL_AUDITS]
    monkeypatch.setattr(figure, "audit_results", lambda method: [*rows, rows[0]])
    with pytest.raises(ValueError, match="one square per control"):
        figure.flagged_audits()


def test_the_squares_of_a_cell_are_its_helper_llms_in_their_order():
    """Another helper LLM enters as one more square, after those the figure names."""
    cells = figure.cells_of([*LISTED, (audits.FINE_TUNED_CONTROLS, MODELS[0], "a new helper")])
    assert sorted(a for found in cells.values() for a in found) == sorted([*LISTED, (audits.FINE_TUNED_CONTROLS, MODELS[0], "a new helper")])
    for (kind, model), found in cells.items():
        assert all(a[:2] == (kind, model) for a in found)
        known = [a[2] for a in found if a[2] in HELPERS]
        assert known == [h for h in HELPERS if h in known] and [a[2] for a in found][len(known):] == ["a new helper"] * (len(found) - len(known))


def test_each_audit_has_one_square_per_test(tmp_path, monkeypatch):
    """A row is a control model, and a block of three columns a kind of user group with the tests in the order of the table.
    A square has the color of its test where the test flags the audit, and it is an outline elsewhere."""
    drawn = []
    monkeypatch.setattr(figure.plt, "close", drawn.append)
    figure.draw(tmp_path / "a.pdf", LISTED, FLAGGED)
    monkeypatch.undo()
    squares = [p for p in drawn[0].axes[0].patches if isinstance(p, Rectangle)]
    figure.plt.close(drawn[0])
    tops = sorted({round(p.get_y(), 3) for p in squares})
    assert (len(squares), len(tops)) == (3 * len(CONTROL_AUDITS), len(MODELS))
    cells = figure.cells_of(LISTED)
    for row, model in zip(tops, MODELS, strict=True):
        inside = sorted((p for p in squares if round(p.get_y(), 3) == row), key=lambda p: p.get_x())
        expected = [(method, audit) for kind in KINDS for method in (WITH_REFERENCE, NO_REFERENCE, BOTH) for audit in cells.get((kind, model), [])]
        for square, (method, audit) in zip(inside, expected, strict=True):
            colors = to_hex(square.get_facecolor()), to_hex(square.get_edgecolor())
            assert colors == ((to_hex(LOOK[method][1]),) * 2 if audit in FLAGGED[method] else ("#ffffff", to_hex(GREY_SOFT)))


def test_the_figure_holds_labels_and_nothing_else(tmp_path):
    figure.draw(tmp_path / "a.pdf", LISTED, FLAGGED)
    text = subprocess.run(["pdftotext", str(tmp_path / "a.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    assert sorted(text.split()) == sorted(WORDS.split())


@pytest.mark.skipif(not PRINTED.exists(), reason="the paper does not hold the figure")
def test_the_printed_figure_is_the_one_of_these_audits(tmp_path):
    figure.draw(tmp_path / "a.pdf", LISTED, FLAGGED)
    pixels = [subprocess.run(["pdftoppm", "-r", "150", str(p)], capture_output=True, check=True).stdout
              for p in (tmp_path / "a.pdf", PRINTED)]
    assert pixels[0] == pixels[1]


def test_the_table_in_the_same_float_is_the_key():
    """The rows of the table have the order and the colors of the squares, and both labels stand on one float."""
    preamble = (PAPER_DIR / "preamble.tex").read_text()
    assert tuple(ROWS) == figure.TESTS
    for method, (color, _) in ROWS.items():
        assert f"\\definecolor{{{color}}}{{HTML}}{{{to_hex(LOOK[method][1])[1:].upper()}}}" in preamble
    [merged] = [f for f in re.findall(r"\\begin\{figure\}.*?\\end\{figure\}", (PAPER_DIR / "sections/6_exp_results.tex").read_text(), re.S)
                if "false_positives.pdf" in f]
    assert all(merged.count(text) == 1 for text in ("\\input{tables/detection_counts_table}", "\\label{fig:res-false-positives}",
                                                    "\\label{tab:res-detection-counts}", "\\caption{"))
