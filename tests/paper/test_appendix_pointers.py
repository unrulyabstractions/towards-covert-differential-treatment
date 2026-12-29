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


def _failures(tmp_path: Path, text: str) -> list[str]:
    spec = importlib.util.spec_from_file_location("check_paper_invariants", ROOT / "script/paper/check_paper_invariants.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PAPER_DIR = tmp_path
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/5_methods.tex").write_text(text)
    return module.pointer_failures()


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
