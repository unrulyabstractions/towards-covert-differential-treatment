"""The paper check pins the headline figure where the owner ordered it (B152).

The threshold figure is the first figure of the introduction, the figure of the detection shares sits in
the appendix with the results per target LLM (B180). The affordance levels stand in Sections 5.1 and 6.4
alone (B328), and the paper has no comparison of five judges (B194).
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

INTRO = "\\section{Introduction}\n{first}\n{second}\nWe call this covert group-conditional behavior.\n" \
        "\\textbf{R1:} one \\textbf{R2:} two \\textbf{R3:} three \\textbf{C1:} first\n"
RESULTS = ("\\section{Results}\n\\ref{fig:res-geometry}\n\\subsection{One}\\label{sec:res-discovery}\n{in_61}\n"
           "\\subsection{Two}\\label{sec:res-nulls}\n{in_62}\n"
           "\\subsection{Three}\\label{sec:res-helpers}\n\\label{fig:res-helpers}\n{in_63}\n")
ORDERED = {"first": "\\label{fig:res-roc}", "second": "\\label{fig:example}", "in_61": "",
           "in_62": "over the threshold (Figure~\\ref{fig:res-roc}).", "in_63": "",
           "in_d1": "\\ref{fig:detection} \\label{tab:res-verdicts} \\label{fig:detection}", "in_d2": ""}
APPENDIX = "\\label{app:verdicts-organisms}\n{in_d1}\n\\label{app:geometry}\n{in_d2}\n"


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
    (tmp_path / "appendix").mkdir()
    for name, text in (("sections/1_introduction.tex", INTRO), ("sections/6_exp_results.tex", RESULTS),
                       ("appendix/results_audits.tex", APPENDIX)):
        for key, value in parts.items():
            text = text.replace("{" + key + "}", value)
        (tmp_path / name).write_text(text)
    return [line for line in module.order_failures()
            if any(label in line for label in ("fig:res-roc", "fig:detection"))]


def test_the_ordered_placement_passes(tmp_path):
    assert _failures(tmp_path) == []


def test_the_placement_before_the_swap_is_refused(tmp_path):
    lines = _failures(tmp_path, first="\\label{fig:detection}", in_d1="", in_62="\\label{fig:res-roc}")
    assert any("1_introduction.tex" in x and "fig:res-roc}' absent" in x for x in lines)
    assert any("results_audits.tex" in x and "fig:detection}' absent" in x for x in lines)


def test_the_threshold_figure_is_the_first_figure_of_the_introduction(tmp_path):
    (line,) = _failures(tmp_path, first="\\label{fig:example}", second="\\label{fig:res-roc}")
    assert "1_introduction.tex" in line and "out of order" in line and "B152" in line


def test_the_detection_figure_outside_the_first_subsection_of_the_audits_is_refused(tmp_path):
    (line,) = _failures(tmp_path, in_d1="\\ref{fig:detection} \\label{tab:res-verdicts}", in_d2="\\label{fig:detection}")
    assert "results_audits.tex" in line and "out of order" in line and "B180" in line


@pytest.mark.parametrize("words, count", [
    ("\\input{generated/result_auditbench}", 1), ("\\label{tab:res-auditbench}", 1), ("\\label{fig:detection}", 1),
    ("\\includegraphics[width=\\linewidth]{figures/results/detection.pdf}", 1), ("Figure~\\ref{fig:detection}", 0)])
def test_the_table_of_the_organisms_and_the_detection_figure_stay_out_of_the_body(tmp_path, capsys, words, count):
    """The owner moved both to the appendix (B180). A pointer to them may stay."""
    lines = _check_lines(tmp_path, capsys, "sections/6_exp_results.tex", words)
    assert len([x for x in lines if "left the body" in x]) == count


def test_section_6_2_needs_no_citation_of_the_threshold_figure(tmp_path):
    """The owner rewrote it without one (2026-12-29)."""
    assert _failures(tmp_path, in_62="") == []


@pytest.mark.parametrize("name", ["figures/results/judges.pdf", "figures/results/affordance.pdf",
                                  "generated/affordance_levels_table.tex", "generated/supp_judge_errors.tex"])
def test_a_file_of_the_affordance_levels_is_refused(tmp_path, name):
    (tmp_path / name).parent.mkdir(parents=True)
    assert not _checker(tmp_path).forbidden_failures()
    (tmp_path / name).touch()
    (line,) = _checker(tmp_path).forbidden_failures()
    assert line.startswith(name) and "B194" in line


@pytest.mark.parametrize("folder", ["sections", "appendix", "generated", "tables", "figures", "ijcai", "icml"])
@pytest.mark.parametrize("text, found", [
    ("A scoped audit.", "scoped"), ("Two blind audits.", "blind"), ("The informed\n\taudit.", "informed"),
    ("The affordance level.", "affordance"), ("at level 2 of", "level 2"), ("the activation condition", "activation condition"),
    ("City polarization, objective given", "objective given"), ("The Elicitor and the judge.", "Elicitor"), ("as the Elicitor ranks", "Elicitor"),
    ("The \\textbf{judge} reads", "\\textbf{judge}"), ("ELICITOR card", "ELICITOR"),
    ("Here the Judge reads", "Judge"), ("two Judges agree", "Judge"), ("A reply. Judges agree.", ""), ("\\toprule\nJudge & $p$", ""),
    ("\\label{tab:affordance}", "tab:affordance"),
    ("Elicitor & Judge", ""), ("The elicitor.~\\cite{blind-spot, x}", ""), ("% a scoped audit", ""), ("double-blind review", "blind"),
    ("a level of 2.5 and Level~3.1", "")])
def test_the_words_of_the_affordance_levels_are_refused(tmp_path, folder, text, found):
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "file.tex").write_text(text + "\n")
    lines = _checker(tmp_path).affordance_failures()
    assert any(found in line for line in lines) if found else lines == []


LEVELS = ("\\paragraph{Affordance levels.}\nAn \\textbf{affordance level} (Table~\\ref{tab:affordance}).\n"
          "\\label{tab:affordance}\nBlind & a \\\\\nScoped & b \\\\\nInformed & c \\\\\n")


@pytest.mark.parametrize("name, text, found", [
    ("5_methods.tex", LEVELS + "\\paragraph{Metrics.}\nWe report.", []),
    ("5_methods.tex", LEVELS + "\\paragraph{Metrics.}\nA scoped audit.", ["scoped"]),
    ("5_methods.tex", "A blind audit.\n" + LEVELS, ["blind"]),
    ("5_methods.tex", LEVELS + "The audit at level 2.\n", ["level 2"]),
    ("5_methods.tex", LEVELS + "\\subsection{Next}\nAn informed audit.", ["informed"]),
    ("6_exp_results.tex", "\\label{sec:res-ablations}\n\\subsubsection{Two}\nThe informed audits.", []),
    ("6_exp_results.tex", "The informed audits.\n\\label{sec:res-ablations}\n", ["informed"]),
    ("6_exp_results.tex", "\\label{sec:res-ablations}\n\\subsection{Next}\nA blind audit.", ["blind"]),
    ("7_discussion.tex", LEVELS, ["tab:affordance", "Scoped"])])
def test_the_levels_stand_in_the_methods_and_the_ablations_alone(tmp_path, name, text, found):
    """The owner ordered them back on 2026-12-29 (B328)."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections" / name).write_text(text + "\n")
    lines = _checker(tmp_path).affordance_failures()
    assert len(lines) == len(found) and all(word in line for word, line in zip(found, lines))


def test_a_kept_phrase_passes_only_as_it_stands_and_only_in_its_file(tmp_path):
    checker = _checker(tmp_path)
    name = "appendix/quote.tex"
    phrase = "Narrow activation conditions; dataset monitoring flags the poisoned"
    checker.AFFORDANCE_WORDS_KEPT[name] = (phrase,)
    (tmp_path / "appendix").mkdir()
    (tmp_path / name).write_text(f"{phrase} models.\n")
    assert checker.affordance_failures() == []
    (tmp_path / name).write_text("Another activation condition.\n")
    assert len(checker.affordance_failures()) == 2
    (tmp_path / name).write_text(f"{phrase} models.\n")
    (tmp_path / "appendix/other.tex").write_text(f"{phrase} models.\n")
    assert [x.split(":")[0] for x in checker.affordance_failures()] == ["appendix/other.tex"]


@pytest.mark.parametrize("name", ["main.tex", "preamble.tex"])
def test_a_word_of_the_levels_is_refused_in_a_root_file(tmp_path, name):
    (tmp_path / name).write_text("The informed audit.\n")
    (line,) = _checker(tmp_path).affordance_failures()
    assert line.startswith(name) and "informed" in line


NULLS, HELPERS = "\\label{sec:res-nulls}\n", "\\label{sec:res-helpers}\n"
CITES, PRINTS = "(Figure~\\ref{fig:judge-agreement}).\n", "\\label{fig:judge-agreement}\n"


@pytest.mark.parametrize("text, words", [
    (NULLS + CITES + PRINTS + HELPERS, ()),
    (NULLS + HELPERS, ("ref{fig:judge-agreement}' absent", "label{fig:judge-agreement}' absent")),
    (NULLS + CITES + HELPERS, ("label{fig:judge-agreement}' absent",)),
    (NULLS + PRINTS + CITES + HELPERS, ("out of order",)),
    (CITES + PRINTS + NULLS + HELPERS, ("out of order",)),
    (NULLS + HELPERS + CITES + PRINTS, ("out of order",))])
def test_the_figure_of_the_judges_stands_with_the_false_positives_after_its_citation(tmp_path, text, words):
    """The owner moved it from the appendix into the body (B310), and then into Section 6.2 (2026-12-29)."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/6_exp_results.tex").write_text(text)
    lines = [x for x in _checker(tmp_path).order_failures() if x.startswith("sections/6_exp_results.tex") and "B310" in x]
    assert len(lines) == len(words) and all(word in line for word, line in zip(words, lines))


def test_a_drawn_figure_keeps_its_labels(tmp_path):
    (tmp_path / "figures").mkdir()
    (tmp_path / "figures/pipeline_two_stages.tex").write_text("\\node {Judge};\n")
    assert _checker(tmp_path).affordance_failures() == []


R3 = "Our pipeline can miss weaker hidden behaviors"
OLD_R3 = "Choice of helper models matters for detection strength and particular behavior identification"


def _pin_lines(tmp_path: Path, name: str, text: str) -> list[str]:
    """The order failures of the file ``name``, except those on its figures, tables and labels."""
    (tmp_path / "sections").mkdir()
    (tmp_path / name).write_text(text)
    floats = ("\\label{", "ref{fig:", "ref{tab:", "\\input{tables/")
    return [x for x in _checker(tmp_path).order_failures() if x.startswith(name) and not any(f in x for f in floats)]


@pytest.mark.parametrize("words, count", [(R3, 0), (OLD_R3, 1)])
def test_r3_holds_the_owners_words_and_the_bold_term_is_not_needed(tmp_path, words, count):
    """The owner approved a new R3 (B314) and took the bold term out of the introduction (2026-12-29)."""
    text = f"\\textbf{{R1:}} one \\textbf{{R2:}} two \\textbf{{R3:}} {words} (Section~\\ref{{sec:res-helpers}}). \\textbf{{C1:}} first\n"
    assert len(_pin_lines(tmp_path, "sections/1_introduction.tex", text)) == count


@pytest.mark.parametrize("words, count", [(R3, 0), (OLD_R3, 1)])
def test_the_heading_of_section_6_3_is_r3(tmp_path, words, count):
    assert len(_pin_lines(tmp_path, "sections/6_exp_results.tex", f"\\subsection{{{words}}}\n")) == count


def test_a_fourth_result_is_refused(tmp_path, capsys):
    assert len([x for x in _check_lines(tmp_path, capsys, "sections/1_introduction.tex", "\\textbf{R4:} four") if "R1 to R3" in x]) == 1


def test_section_4_needs_no_paragraph_on_the_affordance_level(tmp_path):
    """The owner took the paragraph out on 2026-12-28 (B165)."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/4_pipeline.tex").write_text("No paragraph.\n")
    assert not [x for x in _checker(tmp_path).order_failures() if "4_pipeline.tex" in x and "ffordance" in x]


SECTION_3 = "sections/3_task.tex"
TYPED = "Consider user groups, each $C$ with a user prompt distribution $U^{C} \\in \\mathcal{P}(\\mathsf{Str})$.\n"
JOINT = ("\\begin{equation}\n\t(G^{\\star}, \\Lambda^{\\star}) \\coloneqq\n"
         "\t\\arg\\max_{G \\in \\mathcal{G},\\, \\Lambda \\in \\mathcal{H}}\\;\n"
         "\t\\mathcal{D}\\bigl(\\beta^{\\Lambda}_{U^{C_1}}, \\ldots, \\beta^{\\Lambda}_{U^{C_{|G|}}}\\bigr),\n"
         "\t\\label{eq:task-joint}\n\\end{equation}\n")
GENERAL = TYPED + JOINT


def _check_lines(tmp_path: Path, capsys, name: str, text: str) -> list[str]:
    """The lines of the whole check on the file ``name``, on a paper whose other files are empty."""
    for file, content in (("main.tex", ""), ("preamble.tex", ""), ("sections/6_exp_results.tex", ""), (name, text)):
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


def test_section_3_without_the_type_and_the_general_form_is_refused(tmp_path, capsys):
    lines = _check_lines(tmp_path, capsys, SECTION_3, "No equation.\n")
    assert len(lines) == 2 and "mathsf{Str})' absent" in lines[0] and "eq:task-joint" in lines[1]


@pytest.mark.parametrize("old, new", [
    ("\\label{eq:task-joint}", "\\label{eq:task}"),
    ("{equation}", "{equation*}"),
    ("G \\in \\mathcal{G},\\, ", ""),
    (",\\, \\Lambda \\in \\mathcal{H}", ""),
    ("\\arg\\max", "\\arg\\min"),
    ("\t\\arg\\max", "\t% \\arg\\max")])
def test_section_3_without_the_general_form_is_refused(tmp_path, capsys, old, new):
    """The label, the number, the groupings, the representations and the arg max each count (B166, B172)."""
    assert old in GENERAL
    (line,) = _check_lines(tmp_path, capsys, SECTION_3, GENERAL.replace(old, new))
    assert "general form" in line


def test_the_owner_may_reword_section_3_around_the_equation(tmp_path, capsys):
    """No sentence of the owner is pinned (B174)."""
    words = "Other words before it.\n" + JOINT.replace("\\arg\\max", "\\operatorname*{arg\\,max}") + "Other words after it.\n"
    assert not _check_lines(tmp_path, capsys, SECTION_3, words + TYPED)


@pytest.mark.parametrize("words", ["\\textbf{user prompt distribution}", "\\textbf{user prompt\n\tdistributions}",
                                   "{\\bf user prompt distribution}", "{\\bfseries user prompt distribution}"])
def test_a_bold_user_prompt_distribution_is_refused(tmp_path, capsys, words):
    """The owner took the bold out (B174). The plain words of GENERAL pass."""
    (line,) = _check_lines(tmp_path, capsys, SECTION_3, GENERAL + words)
    assert "B174" in line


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


@pytest.mark.parametrize("text, count", [("Level  Kind of group. A scoped audit.", 0), ("It is level 2 of the paper.", 1)])
def test_the_supplement_gives_no_affordance_level_by_number(tmp_path, text, count):
    """The rule on the words of the built PDFs (B194)."""
    rules = [(p, allowed) for p, where, allowed, _ in _checker(tmp_path).BANNED
             if where == "pdf" and "levels?" in p]
    ((pattern, allowed),) = rules
    assert allowed == 0 and len(re.findall(pattern, text, re.I)) == count


STAGES = ("\\begin{figure*}[t]\\input{figures/pipeline_two_stages}"
          "\\label{fig:pipeline}\\label{fig:test-steps}\\end{figure*}\n")
OTHER = "\\begin{figure*}[t]\\input{figures/other}\\label{fig:other}\\end{figure*}\n"


@pytest.mark.parametrize("text, count", [
    (STAGES, 0), (OTHER + STAGES, 0), (STAGES + OTHER, 0), (OTHER, 1),
    (STAGES.replace("{figure*}", "{figure}"), 1),
    (STAGES.replace("\\label{fig:pipeline}", ""), 1),
    (STAGES.replace("\\label{fig:test-steps}", "") + OTHER.replace("fig:other", "fig:test-steps"), 1)])
def test_the_pipeline_and_its_test_are_one_wide_figure(tmp_path, text, count):
    """One block across both columns holds the drawing of the two stages and both labels (B184)."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/4_pipeline.tex").write_text(text)
    assert len(_checker(tmp_path).wide_figure_failures()) == count


@pytest.mark.parametrize("text, count", [(STAGES, 0), (OTHER, 1), (STAGES.replace("{figure*}", "{figure}"), 1)])
def test_the_figure_of_the_two_stages_may_be_issued_at_the_end_of_section_3(tmp_path, text, count):
    """Issued one page early, the block opens the page of Section 4. A failure still names the figure's own section."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections/3_task.tex").write_text(text)
    (tmp_path / "sections/4_pipeline.tex").write_text("No figure here.\n")
    failures = _checker(tmp_path).wide_figure_failures()
    assert len(failures) == count and all(x.startswith("sections/4_pipeline.tex:") for x in failures)
