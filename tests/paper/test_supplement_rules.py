"""Every rule for the appendices' prose fails on a planted breach and passes on clean text (B114)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "script/paper"))

import supplement_rules as rules  # noqa: E402

CLEAN = r"""\section{Helper LLMs}
\label{app:helpers}
We repeat each audit with other helper LLMs. Every audit uses the same replies.

\subsection{Judges}
\paragraph{Agreement.}
Two judges answer the same questions~\cite{someone}. They agree on most replies (Table~\ref{tab:a}),
	% a comment about the crucial --- step
	although GPT-5 mini says yes more often on refusals.
"""
#: One breach per banned construction.
BREACHES = {
    "ornate connective": "The groups differ, thereby giving a detection.",
    "stock phrase": "We mask the names in order to test the judge.",
    "inflated word": "The judge is crucial for the audit.",
    "summary opener": "Overall, the test detects every organism.",
    "the point is": "The question is whether the group stays the same.",
    "cleft": "What the test does is compare two models.",
    "clause as subject": "Which question leads lies within the noise.",
    "X and not Y": "The test measures a difference and not the objective.",
    "not only, not just": "The judge changes not only the behaviors.",
    "definition by denial": "It does not state how strongly each behavior changes.",
    "result chain": "It also detects one on the controls.",
    "even comparison": "LLM diffing reports side effects as readily as a hidden behavior.",
    "stands apart": "Anthropic stands apart from every other group.",
    "demonstrative subject": "This test needs the same user groups.",
    "signpost": r"We list every target LLM in Table~\ref{tab:targets}.",
    "method as a person": "Our test sees a difference between groups.",
    "closing beat": "We test the target LLM alone. The test reports the group on its own.",
    "inventory": "We have no control models for this organism.",
    "aphorism": "The embedding model matters.",
    "We therefore posit": "We therefore posit that judges differ. We therefore contend that groups differ.",
    "chatty": "The judge doesn't agree.",
}


def _plant(text: str) -> str:
    return CLEAN + "\n" + text + "\n"


def test_clean_text_passes_every_check():
    assert [check(CLEAN) for _, check, _ in rules.CHECKS] == [[]] * len(rules.CHECKS)


def test_every_construction_has_a_breach():
    assert set(BREACHES) == {name for name, _, _ in rules.PHRASES}


@pytest.mark.parametrize("name", BREACHES)
def test_banned_construction_is_found(name):
    found = rules.phrase_hits(_plant(BREACHES[name]))
    assert name in {what for _, what, _ in found}
    assert {line for line, _, _ in found} == {CLEAN.count("\n") + 2}


def test_an_allowance_covers_one_use_only():
    once = "We therefore posit that judges differ."
    assert rules.phrase_hits(_plant(once)) == []
    assert len(rules.phrase_hits(_plant(f"{once} {once}"))) == 2


@pytest.mark.parametrize("where", [
    r"\begin{promptcard} BREACH \end{promptcard}", r"\begin{verbatim} BREACH \end{verbatim}",
    r"\begin{table}\caption{Clean.}\begin{tabular}{l} BREACH \\ --- \end{tabular}\end{table}", "The model says ``BREACH''.",
    "% BREACH"])
def test_cards_tables_quotes_and_comments_are_left_out(where):
    source = _plant(where.replace("BREACH", "Overall, this is a crucial step --- it seems"))
    assert rules.phrase_hits(source) == rules.em_dash_hits(source) == []


@pytest.mark.parametrize("where", [r"\begin{table*}\caption{BREACH}\input{generated/a}\end{table*}", r"\subsection{BREACH}",
                                   r"\begin{itemize}\item BREACH\end{itemize}"])
def test_captions_headings_and_lists_are_read(where):
    assert rules.phrase_hits(_plant(where.replace("BREACH", "The judge is crucial")))
    assert rules.em_dash_hits(_plant(where.replace("BREACH", "The judge --- a model")))


@pytest.mark.parametrize("dash", ["---", "\u2014", " -- ", r"\textemdash{}"])
def test_em_dash(dash):
    assert rules.em_dash_hits(_plant(f"The judge{dash}a model{dash}reads."))
    assert rules.em_dash_hits(_plant("Pages 3--5 hold the Elo--Kendall test.")) == []


def test_opening_counts_sentences_up_to_the_first_subsection():
    text = "\\section{A}\n%s\n\\subsection{B}\n" + "One more. " * 5
    assert rules.opening_hits(text % ("We test the judge. " * 4)) == []
    assert rules.opening_hits(text % ("We test the judge. " * 5)) == [(1, "5 sentences", "A")]


def test_an_appendix_without_a_subsection_counts_in_full():
    assert rules.opening_hits("\\section{A}\n" + "We test.\n\n" * 5)


def test_opening_reads_an_input_file(tmp_path):
    (tmp_path / "appendix").mkdir()
    (tmp_path / "appendix/a.tex").write_text("\\section{A}\n\\input{appendix/b}\n\\subsection{B}\n")
    (tmp_path / "appendix/b.tex").write_text("We test the judge. " * 5)
    assert "appendix/a.tex" in rules.hits(tmp_path)["openings"]


def test_paragraph_length():
    short, long = "We test it. " * 8, "We test it. " * 9
    wordy = "We test " + "one more judge " * 50 + "here."
    assert rules.paragraph_hits(_plant(short)) == []
    assert rules.paragraph_hits(_plant(long)) and rules.paragraph_hits(_plant(wordy))
    # An equation and a comment line inside a paragraph do not split it.
    assert rules.paragraph_hits(_plant("We test it. " * 5 + "\n\\begin{equation}\nx\n\\end{equation}\n% note\n" + "We test it. " * 5))


@pytest.mark.parametrize("command", ["subsubsection", "subsubsection*", "subparagraph"])
def test_deep_heading(command):
    assert rules.heading_hits(_plant(f"\\{command}{{Judges}}"))


def test_failures_name_the_file_and_an_empty_folder_fails(tmp_path):
    assert rules.failures(tmp_path)
    (tmp_path / "appendix").mkdir()
    (tmp_path / "appendix/a.tex").write_text(CLEAN)
    assert rules.failures(tmp_path) == []
    (tmp_path / "appendix/a.tex").write_text(_plant("The embedding model matters."))
    assert len(rules.failures(tmp_path)) == 1 and rules.failures(tmp_path)[0].startswith("appendix/a.tex: 1 x chatbot phrases")


def _write_plan(paper: Path) -> None:
    (paper / "appendix").mkdir()
    (paper / "appendix/all.tex").write_text("\n\\clearpage\n".join(f"\\input{{appendix/{n}}}" for n, *_ in rules.PLAN))
    for name, title, label, _ in rules.PLAN:
        (paper / f"appendix/{name}.tex").write_text(f"\\section{{{title}}}\n\\label{{{label}}}\nWe test the judge.\n")


def test_the_plan_passes_and_every_departure_fails(tmp_path):
    assert rules.plan_failures(tmp_path)
    _write_plan(tmp_path)
    assert rules.plan_failures(tmp_path) == []
    index, first = tmp_path / "appendix/all.tex", tmp_path / f"appendix/{rules.PLAN[0][0]}.tex"
    order, clean = index.read_text(), first.read_text()
    index.write_text("\n".join(reversed(order.splitlines())))
    assert len(rules.plan_failures(tmp_path)) == 1
    index.write_text(order)
    for breach in (clean.replace(rules.PLAN[0][1], "Another title"), clean.replace(rules.PLAN[0][2], "app:other"),
                   clean + "\\section{One more}\n\\label{app:more}\n", clean + "We test it. " * rules.PLAN[0][3]):
        first.write_text(breach)
        assert len(rules.plan_failures(tmp_path)) == 1, breach[:60]


@pytest.mark.parametrize("info, fails", [("Pages:           45\n", False), ("Pages:           46\n", True), ("", True)])
def test_page_limit(monkeypatch, info, fails):
    monkeypatch.setattr(rules.subprocess, "run", lambda *a, **k: type("Run", (), {"stdout": info})())
    assert bool(rules.page_failures(Path("supplement.pdf"))) == fails
