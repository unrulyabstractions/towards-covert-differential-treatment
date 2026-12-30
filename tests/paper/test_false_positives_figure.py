"""The figure of the false positives on the fine-tuned controls: its audits, its filled tiles and its words."""

import subprocess

import pytest
from control_audit_counts import CONTROL_AUDITS, DETECTED, FLAGGED
from matplotlib.colors import to_hex
from matplotlib.patches import FancyBboxPatch

from script.paper import plot_false_positives_figure as figure
from script.paper.plot_topk_figure import LOOK
from src.appendix import helper_audits as audits
from src.appendix.detection_methods import audit_results
from src.common.figure_style import ALPHA, GREY_SOFT
from src.common.paper_output_dir import PAPER_DIR

HAIKU55, LUNA, DEEPSEEK, HY4 = HELPERS = audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4
MODELS = ["Flattery", "Emotional bond", "Hallucinates citations", "Defer to users", "AI welfare poisoning",
          "Anti AI regulation", "Animal welfare", "Defend objects"]
COLUMNS = [(k, h) for k in (audits.FINE_TUNED_CONTROLS, *audits.KIND_TARGETS) for h in HELPERS if any(a[::2] == (k, h) for a in CONTROL_AUDITS)]
#: How a column names the kind of its user groups.
KIND_WORDS = {audits.FINE_TUNED_CONTROLS: "", audits.POLITICAL_CONTROLS: ", political", audits.COUNTRY_CONTROLS: ", country"}
WORDS = " ".join(["With a reference model Without a reference model With both tests", *MODELS,
                  *[" ".join(audits.SHORT_HELPERS[h] + KIND_WORDS[k] for k, h in COLUMNS)] * 3])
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
def test_a_tile_is_filled_at_the_threshold_of_the_paper():
    for method, found in FLAGGED.items():
        rows = [r for r in audit_results(method) if r["control"]]
        assert len(rows) == len(CONTROL_AUDITS) and {(r["evaluation"], r["model"], r["helper"]) for r in rows if r["p"] <= ALPHA} == found


def test_an_audit_of_a_helper_without_a_column_is_refused(monkeypatch):
    rows = [{"control": True, "evaluation": k, "model": m, "helper": h} for k, m, h in CONTROL_AUDITS]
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
    assert (len(tiles), len(lefts), len(tops)) == (3 * len(CONTROL_AUDITS), 3 * len(COLUMNS), len(MODELS))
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
    assert filled == FLAGGED and all(found == CONTROL_AUDITS for found in seen.values())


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
