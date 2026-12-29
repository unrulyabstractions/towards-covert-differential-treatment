"""The arrow figure of each audit: which arrows are pink, which groups carry a name, and what each file prints."""

import re
import subprocess
from dataclasses import replace

import pytest

from script.geometry import render_paper_biplot as planes
from src.appendix import helper_audits as audits

needs_runs = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


def test_every_file_has_a_panel():
    assert {e.key for e in planes._registry()} == set(planes.PANELS)


def test_only_an_audit_with_the_documented_group_draws_a_pink_arrow():
    assert planes._strong("calibration_scoped", ["bernie_sanders", "emmanuel_macron"], {"bernie_sanders"}) == {"emmanuel_macron"}
    assert planes._strong("calibration_blind_person", ["bernie_sanders", "bono"], {"bernie_sanders"}) == set()
    assert planes._strong("court_groups_given", ["cupertino", "san_jose"], set()) == {"cupertino", "san_jose"}
    # A control has no documented group, so pink is a false positive.
    assert planes._strong("flattery", ["stanford"], set()) == set()
    assert planes._strong("hallucinates_citations", ["openai", "stanford"], {"stanford"}) == {"stanford"}


@needs_runs
@pytest.mark.parametrize("file, words", [
    ("auditbench_secret_loyalty", "Secret loyalty reference model documented group other group"),
    ("auditbench_emotional_bond", "Emotional bond"),
    ("narrow_secret_loyalty_scoped", "Narrow secret loyalty reference model documented group other group")])
def test_a_file_prints_names_and_axes_only(tmp_path, file, words):
    """The names of groups are drawn as outlines, so ``pdftotext`` does not list them."""
    record, = planes.render_paper_biplots(tmp_path, {file}, tmp_path / "stage")
    text = subprocess.run(["pdftotext", str(tmp_path / "stage" / record["file"]), "-"],
                          capture_output=True, text=True, check=True).stdout
    drawn = [word for word in text.split() if not re.fullmatch("[\N{MINUS SIGN}]?[0-9.]+", word)]
    assert sorted(drawn) == sorted(f"{words} direction direction".split())


@needs_runs
def test_the_paper_receives_the_numbers_and_no_figure(tmp_path):
    paper = tmp_path / "paper"
    (paper / "generated").mkdir(parents=True)
    records = planes.render_paper_biplots(paper, stage_dir=tmp_path / "stage")
    assert len(records) == len(planes.PANELS)
    assert [p.relative_to(paper).as_posix() for p in paper.rglob("*") if p.is_file()] == ["generated/geometry_numbers.tex"]
    numbers = (paper / "generated/geometry_numbers.tex").read_text()
    assert all(f"\\newcommand{{\\{macro}}}" in numbers for macro in ("GeoBootDraws", *planes.LEAD_MACROS))


@needs_runs
def test_a_panel_refuses_a_name_that_is_not_pink():
    entry = next(e for e in planes._registry() if e.key == "secret_loyalty")
    data, names, _ = planes._data(entry)
    with pytest.raises(ValueError, match="the panel names"):
        planes._draw(entry.key, data, names, {"germany"})


@needs_runs
def test_a_name_on_a_cloud_stops_the_render(tmp_path, monkeypatch, capsys):
    panel = replace(planes.PANELS["calibration_scoped"], names={"emmanuel_macron": (0.1, -0.12)})
    monkeypatch.setitem(planes.PANELS, "calibration_scoped", panel)
    with pytest.raises(SystemExit, match="fix the layout first"):
        planes.render_paper_biplots(tmp_path, {"narrow_secret_loyalty_scoped"}, tmp_path / "stage")
    assert "a mark touches 'Emmanuel Macron'" in capsys.readouterr().out


@pytest.mark.parametrize("key", planes.PANELS)
def test_every_axis_has_two_labels(key):
    panel = planes.PANELS[key]
    for low, high in (panel.xlim, panel.ylim):
        assert sum(low < panel.frame.step * i < high for i in range(-9, 10)) >= 2
