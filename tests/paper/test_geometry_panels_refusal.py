"""The figures of small panels are not written when the stored answers of a panel are missing."""
from pathlib import Path

import pytest

from script.paper import plot_geometry_panels as panels

GONE = [("one audit", Path("out/a/verdicts_target.jsonl")), ("one audit", Path("out/a/verdicts_base.jsonl"))]


@pytest.fixture
def written(monkeypatch, tmp_path):
    """The files that the script would write, with two answers of one organism and one of a control missing."""
    calls = []
    monkeypatch.setattr(panels, "PAPER_DIR", tmp_path)
    monkeypatch.setattr(panels, "organism_panels", lambda: ([], list(GONE), {}))
    monkeypatch.setattr(panels, "control_panels", lambda: ([], [], [], [("a control", Path("out/b/verdicts_target.jsonl"))]))
    monkeypatch.setattr(panels, "plot_organisms", lambda path, *_: calls.append(path.name))
    monkeypatch.setattr(panels, "plot_controls", lambda path, *_: calls.append(path.name))
    monkeypatch.setattr(panels, "write_numbers", lambda _, path: calls.append(path.name))
    return calls


def test_a_missing_answer_stops_the_script_before_it_writes(written, tmp_path):
    with pytest.raises(SystemExit) as stop:
        panels.main([])
    # A text as the exit code prints it and exits with 1.
    _, *lines = stop.value.code.splitlines()
    assert len(lines) == 3 and not written and not list(tmp_path.iterdir())
    for line, path in zip(lines, ("out/a/verdicts_target.jsonl", "out/a/verdicts_base.jsonl", "out/b/verdicts_target.jsonl")):
        assert line.startswith(path) and "script/data/restore_offloaded_out.py" in line and "IDT_RESTORED_DIR" in line


def test_the_flag_draws_the_other_panels_and_names_the_missing_files(written, capsys):
    panels.main(["--allow-missing"])
    assert written == ["organisms.pdf", "fine_tuned_controls.pdf", "geometry_numbers.tex"]
    assert capsys.readouterr().out.count("LEFT OUT") == 3


def test_every_missing_file_of_a_panel_is_named(monkeypatch, tmp_path):
    monkeypatch.delenv("IDT_RESTORED_DIR", raising=False)
    here = tmp_path / "here.jsonl"
    here.write_text("{}\n")
    with pytest.raises(panels.MissingAnswers) as gone:
        panels._rows(tmp_path / "a.jsonl", here, tmp_path / "b.jsonl")
    assert gone.value.paths == [tmp_path / "a.jsonl", tmp_path / "b.jsonl"]
