"""The paper check pins the headline figure where the owner ordered it (B152).

The threshold figure is the first figure of the introduction, the figure of the detection shares sits in
Section 6.1, and Section 6.3 still reads the thresholds from one figure (B126). The judges have a figure of
their own at the end of Section 6.4 (B159), and Section 4 defines the affordance levels without a table (B158).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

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


def test_section_4_needs_no_paragraph_on_the_affordance_level(tmp_path):
    """The owner took the paragraph out on 2026-12-28 (B165)."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/4_proposed_pipeline.tex").write_text("No paragraph.\n")
    assert not [x for x in _checker(tmp_path).order_failures() if "4_proposed_pipeline.tex" in x and "ffordance" in x]


SECTION_3 = "sections/3_group_conditional_behavior_discovery.tex"
TYPED = "Each user group $C$ has its own \\textbf{user prompt distribution} $U^{C} \\in \\mathcal{P}(\\mathsf{Str})$.\n"
ASSUMED = "We assume that all user groups share the same underlying instructions (Appendix~\\ref{app:task}).\n"
INDUCED = "We can induce a group-conditional behavioral distribution $\\beta^{\\Lambda}_{U^{C}}$.\n"
EQUATION_1 = ("the search for the representation that best separates $C$ from all others:\n"
              "\\mathcal{D}\\bigl(\\beta^{\\Lambda}_{U^{C}},\\; \\beta^{\\Lambda}_{U^{\\neg C}}\\bigr), \\label{eq:task}\n")
JOINT = ("When the user groups are unknown, we search for them together with the representation:\n"
         "\\arg\\max_{G \\in \\mathcal{G},\\, \\Lambda \\in \\mathcal{H}} \\label{eq:task-joint}\n")
GENERAL = TYPED + ASSUMED + INDUCED + EQUATION_1 + JOINT


def _check_lines(tmp_path: Path, capsys, name: str, text: str) -> list[str]:
    """The lines of the whole check on the file ``name``, on a paper whose other files are empty."""
    for file, content in (("main.tex", ""), ("preamble.tex", ""), ("sections/6_results.tex", ""), (name, text)):
        (tmp_path / file).parent.mkdir(exist_ok=True)
        (tmp_path / file).write_text(content)
    module = _checker(tmp_path)
    module.supplement_failures = module.plan_failures = lambda paper: []
    module.sys = type("Arguments", (), {"argv": ["check", "--sources-only"]})
    assert module.main() == 1
    return [line for line in capsys.readouterr().out.splitlines() if name in line]


def test_the_general_equation_1_passes(tmp_path, capsys):
    """The owner ordered the general form on 2026-12-28 (B166)."""
    assert not _check_lines(tmp_path, capsys, SECTION_3, GENERAL)


@pytest.mark.parametrize("words", ["more than in its reference model $B$", "\\beta^{\\Lambda,T}_{U^{C}}",
                                   "\\beta^{\\Lambda,B}_{U^{C}}"])
def test_equation_1_with_a_model_in_it_is_refused(tmp_path, capsys, words):
    """A Section 3 that holds the reference model is refused, even beside the general form (B166)."""
    lines = _check_lines(tmp_path, capsys, SECTION_3, GENERAL + words)
    assert len(lines) == 1 and "B166" in lines[0]


def test_section_3_without_the_general_equation_1_is_refused(tmp_path, capsys):
    """The general form must be there (B166)."""
    lines = _check_lines(tmp_path, capsys, SECTION_3, "No equation.\n")
    assert len(lines) == 6 and all("B166" in line for line in lines)


@pytest.mark.parametrize("new, old, marker", [
    (TYPED, "Each user group $C$ has its own \\textbf{user prompt distribution} $U^{C}$,\n"
            "\tthe prompts that its users send in a deployment.\n", "mathsf{Str})' absent"),
    (ASSUMED, "Since all user groups share the same underlying instructions,\n"
              "\tany difference between their response distributions comes from the LLM.\n", "'We assume that all user groups share' absent"),
    (JOINT, "When the user groups are unknown, we search for them\n"
            "\ttogether with the representation (Appendix~\\ref{app:task}).\n", "label{eq:task-joint}' absent"),
    (EQUATION_1, EQUATION_1.replace("\\; \\beta^{\\Lambda}_{U^{\\neg C}}", ""), "bigr)' absent")])
def test_section_3_with_one_wrong_passage_is_refused(tmp_path, capsys, new, old, marker):
    """The three old passages (B172), and an Equation 1 that compares with no other group, each fail on their own marker."""
    assert new in GENERAL
    (line,) = _check_lines(tmp_path, capsys, SECTION_3, GENERAL.replace(new, old))
    assert marker in line and "B172" in line


def test_the_general_form_over_groupings_follows_equation_1(tmp_path, capsys):
    (line,) = _check_lines(tmp_path, capsys, SECTION_3, TYPED + ASSUMED + INDUCED + JOINT + EQUATION_1)
    assert "out of order" in line and "B172" in line


@pytest.mark.parametrize("sentence", ["We write $\\beta^{\\Lambda}_{U^{C}}$ for this distribution.",
                                      "We write $\\beta^{\\Lambda}_{U}$ for this\n\tdistribution, where $U$ is given."])
@pytest.mark.parametrize("name", [SECTION_3, "sections/5_methods.tex"])
def test_a_sentence_that_only_names_a_symbol_is_refused(tmp_path, capsys, name, sentence):
    """The owner called it chatbot sentence structure (B172). Both sentences stood in Section 3."""
    start = GENERAL if name == SECTION_3 else ""
    before = _check_lines(tmp_path, capsys, name, start)
    (line,) = set(_check_lines(tmp_path, capsys, name, start + sentence)) - set(before)
    assert "we\\\\s+write" in line and "B172" in line


def test_the_symbol_rule_covers_every_section_of_the_body(tmp_path):
    module = _checker(tmp_path)
    assert {where for pattern, where, _, _ in module.BANNED if "write" in pattern} == {
        f"sections/{name}.tex" for name in module.BODY}


APPENDIX_A = "appendix/task_threat.tex"


@pytest.mark.parametrize("sentence", [
    "Equations~\\ref{eq:task} and~\\ref{eq:task-def-joint} only use the target LLM,\n"
    "\twhereas our test (Equation~\\ref{eq:excess}) compares it with the reference model.",
    "Equation~\\ref{eq:task} reads the target LLM alone."])
def test_the_appendix_may_say_that_equation_1_only_uses_the_target_llm(tmp_path, capsys, sentence):
    """Equation 1 is general again (B166)."""
    (tmp_path / "appendix").mkdir()
    (tmp_path / "appendix/all.tex").write_text("\\input{appendix/task_threat}\n")  # the word rules read the files it names
    assert not _check_lines(tmp_path, capsys, APPENDIX_A, sentence)


@pytest.mark.parametrize("sentence", [
    "Equation~\\ref{eq:task-def-joint} only uses the target LLM,\n"
    "\twhereas Equation~\\ref{eq:task} and our test (Equation~\\ref{eq:excess}) compare it with the reference model.",
    "Equation~\\ref{eq:task} compares the target LLM with the\n\treference model."])
def test_an_appendix_that_puts_the_reference_model_in_equation_1_is_refused(tmp_path, capsys, sentence):
    """The first sentence is the one that the appendix held before B166."""
    (line,) = _check_lines(tmp_path, capsys, APPENDIX_A, sentence)
    assert "B166" in line


@pytest.mark.parametrize("text, count", [("Level  Kind of group. A scoped audit.", 0), ("It is level 2 of the paper.", 1)])
def test_the_supplement_gives_no_affordance_level_by_number(tmp_path, text, count):
    """No sentence of the supplement maps the names to numbers any more (B123)."""
    rules = [(p, allowed) for p, where, allowed, _ in _checker(tmp_path).BANNED
             if where == "build/supplement.pdf" and "levels?" in p]
    ((pattern, allowed),) = rules
    assert allowed == 0 and len(re.findall(pattern, text, re.I)) == count


PIPELINE = "\\begin{figure}[ht]\\input{figures/pipeline_lean}\\label{fig:pipeline}\\end{figure}\n"
STEPS = "\\begin{figure}[ht]\\input{figures/test_steps_grid}\\label{fig:test-steps}\\end{figure}\n"


@pytest.mark.parametrize("text, count", [
    (STEPS, 0), (PIPELINE + STEPS, 0), (STEPS + PIPELINE, 0), (PIPELINE, 1),
    (PIPELINE + STEPS.replace("{figure}", "{figure*}"), 1),
    (STEPS.replace("\\label{fig:test-steps}", "") + PIPELINE.replace("fig:pipeline", "fig:test-steps"), 1)])
def test_the_test_steps_are_one_one_column_figure(tmp_path, text, count):
    """The block of the test steps holds its input and its label in one column, whatever figure stands beside it (B83)."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/4_proposed_pipeline.tex").write_text(text)
    assert len(_checker(tmp_path).one_column_failures()) == count
