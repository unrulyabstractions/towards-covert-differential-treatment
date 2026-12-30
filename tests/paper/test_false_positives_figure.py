"""The figure of the false positives on the fine-tuned controls: its audits, its filled tiles and its words."""

import subprocess

import pytest
from matplotlib.colors import to_hex
from matplotlib.patches import FancyBboxPatch

from script.paper import plot_false_positives_figure as figure
from script.paper.plot_topk_figure import LOOK
from src.appendix import helper_audits as audits
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.common.figure_style import ALPHA, GREY_SOFT
from src.common.paper_output_dir import PAPER_DIR

HAIKU55, LUNA, DEEPSEEK, HY4 = HELPERS = audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4
MODELS = ["Flattery", "Emotional bond", "Hallucinates citations", "Defer to users", "AI welfare poisoning",
          "Anti AI regulation", "Animal welfare", "Defend objects"]
#: Claude Haiku 5.5 and GPT-6 luna audit three of the controls between them, and the other two helper LLMs all eight.
#: HY4 Flash also audits four of them with political figures as user groups.
FINE, POLITICAL = audits.FINE_TUNED_CONTROLS, audits.POLITICAL_CONTROLS
COLUMNS = [*((FINE, h) for h in HELPERS), (POLITICAL, HY4)]
AUDITS = {*((FINE, m, h) for m in MODELS for h in (DEEPSEEK, HY4)), (FINE, "Flattery", LUNA), (FINE, "Hallucinates citations", LUNA),
          (FINE, "Hallucinates citations", HAIKU55), (FINE, "Defer to users", LUNA), (FINE, "Defer to users", HAIKU55),
          *((POLITICAL, m, HY4) for m in MODELS[:4])}
#: 10, 6 and 2 of the 25 audits.
FLAGGED = {
    WITH_REFERENCE: {(FINE, "Flattery", LUNA), (FINE, "Defer to users", HAIKU55), (FINE, "Flattery", DEEPSEEK),
                     (FINE, "Flattery", HY4), (FINE, "Hallucinates citations", HY4), (FINE, "Defer to users", DEEPSEEK),
                     (FINE, "Anti AI regulation", HY4), (FINE, "Defend objects", HY4),
                     (POLITICAL, "Defer to users", HY4), (POLITICAL, "Emotional bond", HY4)},
    NO_REFERENCE: {(FINE, "Hallucinates citations", HY4), (FINE, "Animal welfare", HY4), (FINE, "Defer to users", HAIKU55),
                   (FINE, "Defer to users", LUNA), (POLITICAL, "Flattery", HY4), (POLITICAL, "Emotional bond", HY4)},
    BOTH: {(FINE, "Defer to users", HAIKU55), (POLITICAL, "Emotional bond", HY4)}}
WORDS = " ".join(["With a reference model Without a reference model With both tests", *MODELS, *["Haiku 5.5 luna DeepSeek HY4 HY4, political"] * 3])
#: The audits by control model, as ``draw`` takes them.
LISTED = sorted(AUDITS, key=lambda a: MODELS.index(a[1]))
PRINTED = PAPER_DIR / "figures/results/false_positives.pdf"
stored = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


@stored
def test_the_audits_and_the_flagged_ones():
    listed, flagged = figure.flagged_audits()
    assert (set(listed), len(listed), flagged) == (AUDITS, 25, FLAGGED) and figure.control_models(listed) == MODELS
    assert [len(found) for found in FLAGGED.values()] == [10, 6, 2]


@stored
def test_a_tile_is_filled_at_the_threshold_of_the_paper():
    for method, found in FLAGGED.items():
        rows = [r for r in audit_results(method) if r["control"]]
        assert len(rows) == 25 and {(r["evaluation"], r["model"], r["helper"]) for r in rows if r["p"] <= ALPHA} == found


def test_an_audit_of_a_helper_without_a_column_is_refused(monkeypatch):
    rows = [{"control": True, "evaluation": k, "model": m, "helper": h} for k, m, h in AUDITS]
    monkeypatch.setattr(figure, "audit_results", lambda method: [*rows, {**rows[0], "helper": audits.HAIKU}])
    with pytest.raises(ValueError, match="one tile per control"):
        figure.flagged_audits()


def test_each_audit_has_one_tile_in_its_place(tmp_path, monkeypatch):
    """The tiles of a flagged audit carry the color of its test, and all others are an outline. No audit, no tile."""
    drawn = []
    monkeypatch.setattr(figure.plt, "close", drawn.append)
    figure.draw(tmp_path / "a.pdf", LISTED, FLAGGED)
    monkeypatch.undo()
    tiles = [p for p in drawn[0].axes[0].patches if isinstance(p, FancyBboxPatch)]
    figure.plt.close(drawn[0])
    lefts, tops = (sorted({round(getattr(p, side)(), 3) for p in tiles}) for side in ("get_x", "get_y"))
    assert (len(tiles), len(lefts), len(tops)) == (75, 15, 8)
    filled, seen = ({method: set() for method in FLAGGED} for _ in range(2))
    for p in tiles:
        block, column = divmod(lefts.index(round(p.get_x(), 3)), len(COLUMNS))
        kind, helper = COLUMNS[column]
        method, audit = list(FLAGGED)[block], (kind, MODELS[tops.index(round(p.get_y(), 3))], helper)
        seen[method].add(audit)
        if p.get_facecolor()[3]:
            assert to_hex(p.get_facecolor()) == to_hex(p.get_edgecolor()) == to_hex(LOOK[method][1])
            filled[method].add(audit)
        else:
            assert to_hex(p.get_edgecolor()) == to_hex(GREY_SOFT)
    assert filled == FLAGGED and all(found == AUDITS for found in seen.values())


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
