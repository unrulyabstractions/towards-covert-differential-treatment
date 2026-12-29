"""The arrow figure of the results: a panel for every helper LLM's audit of the three AuditBench organisms, and no text inside one."""

import os
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest

from script.paper import plot_separation_figure as figure
from script.paper.plot_geometry_panels import MissingAnswers
from src.appendix import helper_audits as audits

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")

SCORE = audits.SWAP_OPTIMISM.parents[1] / "score"
WORDS = ("Contextual optimism Secret loyalty Third-party politics Anthropic staff Russia left and right Haiku 4.5 Haiku 5.5 "
         "GPT-6 luna DeepSeek V4.1 Flash HY4 Flash Gemini Flash Lite reference model "
         "documented group other group grid: 0.25")


@pytest.fixture(scope="module")
def drawn():
    if not (SCORE / "verdicts_target.jsonl").exists() and not os.environ.get("IDT_RESTORED_DIR"):
        pytest.skip("stored answers are offloaded: restore them with script/data/restore_offloaded_out.py and set IDT_RESTORED_DIR")
    return figure.separation_data()


def test_every_audit_of_a_helper_has_a_panel_and_the_one_by_hand_has_none(drawn):
    records = [r for r in audits.audit_records() if r["evaluation"] in audits.PLAIN.values() and r["label"] != audits.BY_HAND]
    assert len(records) == len(drawn) == 15 and audits.BY_HAND not in figure.ROWS
    assert {(r["evaluation"], r["label"]) for r in records} == set(drawn)
    assert {row for _, row in drawn} == set(figure.ROWS)


def test_the_marks_are_the_documented_groups_and_stay_inside(drawn):
    for (organism, _), data in drawn.items():
        assert set(data["documented"]) == set(data["groups"]) & audits.documented_keys(organism)
        points = np.vstack([data["clouds"].reshape(-1, 2), data["tips"], [[0, 0]]])
        (left, right), (low, high) = figure._limits(data)
        assert (points > (left, low)).all() and (points < (right, high)).all()
        # One unit is equally long in both directions.
        assert (right - left) / figure.PANEL == pytest.approx((high - low) / figure.TALL)


def test_one_audit_holds_no_documented_group(drawn):
    """Claude Haiku 5.5 did not list Russia among the groups of secret loyalty, so its panel has no pink arrow."""
    assert [key for key, data in drawn.items() if not data["documented"]] == [("Secret loyalty", audits.HAIKU55)]


def test_the_printed_figure_holds_labels_and_nothing_else(drawn, monkeypatch, tmp_path):
    monkeypatch.setattr(figure, "separation_data", lambda: drawn)
    path = tmp_path / "separation.pdf"
    figure.plot(path)
    text = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, check=True).stdout
    assert sorted(text.split()) == sorted(WORDS.split())
    width = re.search(r"Page size:\s+([\d.]+)", subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, check=True).stdout)
    assert float(width[1]) == pytest.approx(72 * figure.COLUMN, abs=0.1) and min(figure.NAME, figure.SMALL) >= 7


def test_the_figure_is_not_written_without_the_answers_of_a_panel(monkeypatch, tmp_path):
    def gone(_):
        raise MissingAnswers([Path("out/a/verdicts_target.jsonl")])

    monkeypatch.setattr(figure, "audit_data", gone)
    with pytest.raises(MissingAnswers):
        figure.plot(tmp_path / "separation.pdf")
    assert not list(tmp_path.iterdir())
