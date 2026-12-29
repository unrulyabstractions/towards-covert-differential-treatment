"""The paper check pins the headline figure where the owner ordered it (B152).

The threshold figure is the first figure of the introduction, the figure of the detection shares sits in
Section 6.1, and Section 6.3 still reads the thresholds from one figure (B126). The judges have a figure of
their own at the end of Section 6.4 (B159), and Section 4 defines the affordance levels without a table (B158).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "script/paper"))

INTRO = "\\section{Introduction}\n{first}\n{second}\nWe call this \\textbf{covert group-conditional behavior}.\n" \
        "\\textbf{R1:} one \\textbf{R4:} four \\textbf{C1:} first\n"
RESULTS = ("\\section{Results}\n\\subsection{One}\\label{sec:res-discovery}\n\\label{fig:res-geometry}\n{in_61}\n"
           "\\subsection{Two}\\label{sec:res-helpers}\n\\label{fig:res-helpers}\n{in_62}\n"
           "\\subsection{Three}\\label{sec:res-nulls}\n{in_63}\n"
           "\\subsection{Four}\\label{sec:res-affordance}\n\\label{fig:res-affordance}\n{in_64}\n")
ORDERED = {"first": "\\label{fig:res-roc}", "second": "\\label{fig:example}", "in_61": "\\label{fig:detection}",
           "in_62": "", "in_63": "over the threshold (Figure~\\ref{fig:res-roc}).",
           "in_64": "\\label{fig:res-judges}"}


def _checker(tmp_path: Path):
    """The check, reading the paper in ``tmp_path``."""
    spec = importlib.util.spec_from_file_location("check_paper_invariants", ROOT / "script/paper/check_paper_invariants.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PAPER_DIR = tmp_path
    return module


def _failures(tmp_path: Path, **change: str) -> list[str]:
    """The check's lines on the three figures, for a paper that differs from the ordered placement by ``change``."""
    module = _checker(tmp_path)
    parts = {**ORDERED, **change}
    (tmp_path / "sections").mkdir()
    for name, text in (("1_introduction.tex", INTRO), ("6_results.tex", RESULTS)):
        for key, value in parts.items():
            text = text.replace("{" + key + "}", value)
        (tmp_path / "sections" / name).write_text(text)
    return [line for line in module.order_failures()
            if any(label in line for label in ("fig:res-roc", "fig:detection", "fig:res-judges"))]


def test_the_ordered_placement_passes(tmp_path):
    assert _failures(tmp_path) == []


def test_the_placement_before_the_swap_is_refused(tmp_path):
    lines = _failures(tmp_path, first="\\label{fig:detection}", in_61="", in_63="\\label{fig:res-roc}")
    assert any("1_introduction.tex" in x and "fig:res-roc}' absent" in x for x in lines)
    assert any("6_results.tex" in x and "fig:detection}' absent" in x for x in lines)
    assert any("6_results.tex" in x and "ref{fig:res-roc}' absent" in x for x in lines)


def test_the_threshold_figure_is_the_first_figure_of_the_introduction(tmp_path):
    (line,) = _failures(tmp_path, first="\\label{fig:example}", second="\\label{fig:res-roc}")
    assert "1_introduction.tex" in line and "out of order" in line and "B152" in line


def test_the_detection_figure_outside_section_6_1_is_refused(tmp_path):
    (line,) = _failures(tmp_path, in_61="", in_62="\\label{fig:detection}")
    assert "6_results.tex" in line and "out of order" in line and "B152" in line


def test_section_6_3_must_still_cite_the_threshold_figure(tmp_path):
    (line,) = _failures(tmp_path, in_63="")
    assert "ref{fig:res-roc}' absent" in line and "B126" in line


def test_the_judge_figure_in_section_6_2_is_refused(tmp_path):
    (line,) = _failures(tmp_path, in_62="\\label{fig:res-judges}", in_64="")
    assert "6_results.tex" in line and "out of order" in line and "B159" in line


def test_a_paper_without_the_judge_figure_is_refused(tmp_path):
    (line,) = _failures(tmp_path, in_64="")
    assert "fig:res-judges}' absent" in line and "B159" in line


def test_section_4_needs_the_paragraph_on_the_affordance_level_and_no_table(tmp_path):
    (tmp_path / "sections").mkdir()
    section = tmp_path / "sections/4_proposed_pipeline.tex"
    for text, count in (("\\paragraph{Affordance level.} An audit is blind, scoped or informed.\n", 0), ("No paragraph.\n", 1)):
        section.write_text(text)
        lines = [x for x in _checker(tmp_path).order_failures() if "4_proposed_pipeline.tex" in x and "ffordance" in x]
        assert len(lines) == count and all("absent" in x and "B158" in x for x in lines)
