"""An appendix pointer of the body closes its section or subsection and never stands in the middle of it (B176)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "script/paper"))

#: The shape of the delivered text: each unit closes with its pointers, and a float and a held passage keep theirs.
DELIVERED = r"""
\section{Methods}
\label{sec:methods}

We audit target LLMs.
\movable{power}{%
	\paragraph{Power.}
	Power comes from \textbf{instructions} (Appendix~\ref{app:held}).}

\begin{table}[ht]
	\caption{A table (Appendix~\ref{app:float}).}
\end{table}

\paragraph{Metrics.}
We report a detection.

We give the size of each audit in Appendix~\ref{app:settings},
	and every prompt in Appendix~\ref{app:protocol}.

%-----------------------------------
\subsection{Comparing}
\label{sec:comparing}

We compare the replies.

We give the pooling of replies in Appendix~\ref{app:cal-unit}.
\FloatBarrier
"""


def _checker(tmp_path: Path, text: str):
    spec = importlib.util.spec_from_file_location("check_paper_invariants", ROOT / "script/paper/check_paper_invariants.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PAPER_DIR = tmp_path
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/5_methods.tex").write_text(text)
    return module


def _failures(tmp_path: Path, text: str) -> list[str]:
    return _checker(tmp_path, text).pointer_failures()


def test_pointers_that_close_their_section_pass(tmp_path):
    assert _failures(tmp_path, DELIVERED) == []


@pytest.mark.parametrize("old", ["We audit target LLMs", "We report a detection", "We compare the replies"])
def test_a_pointer_in_the_middle_of_a_section_is_refused(tmp_path, old):
    assert DELIVERED.count(old) == 1
    (line,) = _failures(tmp_path, DELIVERED.replace(old, old + r" (Appendix~\ref{app:x}) in every audit"))
    assert "sections/5_methods.tex" in line and "app:x" in line and "B176" in line


def test_a_pointer_in_the_middle_of_the_only_paragraph_is_refused(tmp_path):
    (line,) = _failures(tmp_path, "\\section{One}\nWe assume this (Appendix~\\ref{app:x}) for all groups.\nWe go on.\n")
    assert "app:x" in line and "B176" in line


def test_a_sentence_after_the_closing_pointers_is_refused(tmp_path):
    lines = _failures(tmp_path, DELIVERED.replace("%-----------------------------------", "\nWe add a paragraph.\n"))
    assert len(lines) == 2 and "app:settings" in lines[0] and "app:protocol" in lines[1]


A, B, C = "We describe a in Appendix~\\ref{app:a}.", "We describe b in Appendix~\\ref{app:b}.", "We then do c."


@pytest.mark.parametrize("closing", [
    f"{C}\n{A}\n{B}", f"{A}\n{B}", f"\\heldpointer{{k}}\n{A}", f"{A}\n\\heldpointer{{k}}", "\\heldpointer{k}",
    "We describe a, e.g. its size, in Appendix~\\ref{app:a}, and the rest (cf. Smith et al. 2026) in Appendix~\\ref{app:b}."])
def test_a_closing_paragraph_that_ends_with_its_pointers_passes(tmp_path, closing):
    assert _failures(tmp_path, f"\\section{{One}}\nWe begin.\n\n{closing}\n") == []


@pytest.mark.parametrize("closing, pointer", [
    (f"We do a. {A} {C}", "app:a"), (f"{A}\n{C}\n{B}", "app:a"), (f"{A[:-1]} (as before). {C}", "app:a"),
    (f"\\heldpointer{{k}} {C}", "\\heldpointer{k}"), (f"{C}\n\\heldpointer{{k}}\n{C}\n{B}", "\\heldpointer{k}")])
def test_a_sentence_without_a_pointer_after_one_with_a_pointer_is_refused(tmp_path, closing, pointer):
    (line,) = _failures(tmp_path, f"\\section{{One}}\nWe begin.\n\n{closing}\n")
    assert pointer in line and "B176" in line


def test_a_held_pointer_in_the_middle_of_a_section_is_refused(tmp_path):
    (line,) = _failures(tmp_path, f"\\section{{One}}\nWe begin.\n\\heldpointer{{k}}\n\n{A}\n")
    assert "heldpointer{k}" in line


STAND_IN = "\\expandafter\\newcommand\\csname pointer@k\\endcsname{Appendix~\\ref{app:r} gives it.}\n"
HELD = "\\section{One}\nWe begin.\n\\movable{k}{\\subsection{Held} Text {in braces}.}\n\nWe go on.\n\n" + A + "\n%s\n\\subsection{Two}\nWe end.\n%s"


def test_a_heading_inside_the_switch_of_the_autoformalization_opens_a_section(tmp_path):
    text = "\\section{One}\nWe begin.\n\n" + A + "\n\\theory{\\subsection{Two}\n\\label{sec:two}}\n"
    assert _checker(tmp_path, text).pointer_failures() == []


def test_a_passage_inside_the_switch_of_the_autoformalization_is_text(tmp_path):
    (line,) = _checker(tmp_path, "\\section{One}\n" + A + "\n\\theory{We go on \\emph{here}.}\n").pointer_failures()
    assert "app:" in line


def _stand_ins(tmp_path: Path, text: str, root: str = "main.tex", definition: str = STAND_IN) -> list[str]:
    module = _checker(tmp_path, text)
    (tmp_path / root).parent.mkdir(exist_ok=True)
    (tmp_path / root).write_text(definition)
    return module.stand_in_failures()


def test_a_stand_in_that_closes_the_section_of_its_passage_passes(tmp_path):
    assert _stand_ins(tmp_path, HELD % ("\\heldpointer{k}", "")) == []


@pytest.mark.parametrize("root", ["main.tex", "icml/icml.tex"])
@pytest.mark.parametrize("here, later", [("", ""), ("", "\\heldpointer{k}"), ("\\heldpointer{other}", ""),
                                         ("% \\heldpointer{k}", ""), ("\\heldpointer{k}\n\nWe add this.", "")])
def test_a_stand_in_that_does_not_close_the_section_of_its_passage_is_refused(tmp_path, root, here, later):
    (line,) = _stand_ins(tmp_path, HELD % (here, later), root)
    assert "heldpointer{k}" in line and root in line and "B176" in line


OPENED = "\\section{One}\nWe begin.\n%s\n\\subsection{Two}\nWe go on.\n\\movable{k}{Text.}\n\nWe end.\n"


def test_a_stand_in_may_close_the_opening_of_the_section_instead(tmp_path):
    """The owner put the one of code-link there on 2026-12-29 (B232)."""
    assert _stand_ins(tmp_path, OPENED % "\\heldpointer{k}") == []


def test_a_stand_in_that_closes_neither_place_is_refused(tmp_path):
    (line,) = _stand_ins(tmp_path, OPENED % "")
    assert "heldpointer{k}" in line and "B176" in line


def test_a_passage_without_a_stand_in_needs_no_held_pointer(tmp_path):
    use = "\\newcommand{\\heldpointer}[1]{\\csname pointer@#1\\endcsname}\n% " + STAND_IN
    assert _stand_ins(tmp_path, HELD % ("", ""), definition=use) == []
