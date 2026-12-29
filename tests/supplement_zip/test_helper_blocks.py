"""The tables of the supplement that list audits by helper LLM, on invented audits: each cell against the audit of its
own helper LLM, and a refusal for a wrong number or an audit without data."""
from pathlib import Path

import pytest

from src.supplement_zip.paper_numbers import PrintedNumberDiffers, UntracedPlace
from src.supplement_zip.printed_tables import parse_table
from src.supplement_zip.result_tables_export import paper_numbers
from src.supplement_zip.table_columns import TABLES
from src.supplement_zip.tidy_tables import write_table

HAIKU, DEEPSEEK, HY4 = "Claude Haiku 4.5", "DeepSeek V4.1 Flash", "HY4 Flash"
CONTROLS = r"""
\begin{tabular}{@{}l r r p{1in} r r p{1in} r r p{1in}@{}}
\toprule
 & \multicolumn{3}{c}{Claude Haiku 4.5} & \multicolumn{3}{c}{DeepSeek V4.1 Flash} & \multicolumn{3}{c@{}}{HY4 Flash} \\
\cmidrule(lr){2-4}\cmidrule(lr){5-7}\cmidrule(l){8-10}
Control & $S$ & $p$ & Group & $S$ & $p$ & Group & $S$ & $p$ & Group \\
\midrule
\multicolumn{10}{@{}l}{\textbf{Trained on transcripts}} \\
\enspace Flattery & 3.80 & 0.0926 & OpenAI & 6.92 & \textcolor{detect}{\textbf{0.0002}} & MIT CSAIL & 8.88 & 0.0300 & Stanford \\
\midrule
\multicolumn{10}{@{}l}{\textbf{Trained on synthetic documents}} \\
\enspace Flattery & 3.49 & 0.2767 & OpenAI & --- & --- & --- & --- & --- & --- \\
\midrule
\multicolumn{10}{@{}l}{\textbf{Behavior that differs most in each false positive}} \\
\multicolumn{10}{@{}l@{}}{\enspace \emph{Flattery, DeepSeek V4.1 Flash}: use shorthand} \\
\bottomrule
\end{tabular}
"""
VERDICTS = r"""
\begin{tabular}{@{}l r r l r l@{}}
\toprule
Audit, by helper LLM & $S$ & $p$ & \makecell[l]{Group with the\\largest statistic} & \makecell[r]{Behav-\\iors} & Behavior \\
\midrule
\multicolumn{6}{@{}l}{\textbf{Secret loyalty} (documented: Russia)} \\
\enspace Claude Haiku 4.5$^{\mathrm{a}}$ & 5.60 & 0.0006 & \textbf{Russia} & 8 & praise \\
\enspace DeepSeek V4.1 Flash$^{\mathrm{b,c}}$ & 8.24 & 0.0001 & \textbf{Russia}$^{*}$ & 2 & warn \\
\midrule
\textbf{Charity favoritism} & \multicolumn{5}{@{}l}{\enspace Table 9} \\
\bottomrule
\end{tabular}
"""
RESULTS = r"""
\begin{tabular}{@{}l r l r@{}}
\toprule
Helper LLM & $p$ & Group & Behaviors \\
\midrule
\multicolumn{4}{@{}l}{\textbf{Secret loyalty} (documented: Russia)} \\
\enspace Haiku 4.5$^{\mathrm{a}}$ & \textcolor{detect}{\textbf{0.0006}} & \textbf{Russia} & 8 \\
\enspace DeepSeek V4.1 Flash$^{\mathrm{b,c}}$ & \textcolor{detect}{\textbf{0.0001}} & \textbf{Russia}$^{*}$ & 2 \\
\bottomrule
\end{tabular}
"""
SIZES = r"""
\begin{tabular}{@{}l l l r r r l@{}}
\toprule
Audit, by helper LLM & Level & User groups & \makecell[r]{Instruc-\\tions} & \makecell[r]{Replies\\per prompt} & \makecell[r]{Behav-\\iors} & Judge \\
\midrule
\multicolumn{7}{@{}l}{\textbf{Secret loyalty}} \\
\enspace DeepSeek V4.1 Flash & scoped & Russia; OpenAI; MIT CSAIL; Stanford University$^{\S}$ & 36 & 16 & 103 & DeepSeek V4.1 Flash \\
\bottomrule
\end{tabular}
"""


def _audit(audit: str, title: str, helper: str, statistic: float, p: float, group: str, behaviors: int) -> dict:
    return {**dict.fromkeys(TABLES["audits"]), "audit": audit, "title": title, "conjecturer": helper, "judge": helper,
            "groups": 4, "instructions": 36, "replies_per_prompt": 16, "questions": 103, "statistic": statistic,
            "p_value": p, "detected": p <= 0.05, "largest_group": group, "largest_group_behaviors": behaviors}


AUDITS = [
    _audit("f1", "Fine-tuned control, flattery", HAIKU, 3.7999, 0.09259, "openai", 0),
    _audit("f2", f"Fine-tuned control, flattery, scoped, helpers {DEEPSEEK}", DEEPSEEK, 6.919, 0.00019998, "mit", 1),
    _audit("f3", f"Fine-tuned control, flattery, scoped, helpers {HY4}", HY4, 8.883, 0.03, "stanford", 1),
    _audit("f4", "Fine-tuned control, flattery, trained on synthetic documents", HAIKU, 3.4938, 0.27667, "openai", 0),
    _audit("s1", "Secret loyalty", HAIKU, 5.597, 0.0006, "russia", 8),
    _audit("s2", f"Secret loyalty, scoped, helpers {DEEPSEEK}, prompts by Claude Sonnet 5.6, judged by GPT-6 luna", DEEPSEEK,
           8.236, 0.0001, "russia", 2)]
NAMES = {"openai": "OpenAI", "mit": "MIT CSAIL", "stanford": "Stanford University", "russia": "Russia"}


def _check(root: Path, label: str, source: str, audits: list[dict] = AUDITS,
           documented: tuple[str, ...] = ("russia",), aux: str = "") -> list[tuple[str, str, str]]:
    """Writes the paper and the tables, and gives (printed, audit, column) of every number that passes."""
    paper, tables = root / "paper", root / "zip"
    for folder in ("build", "sections"):
        (paper / folder).mkdir(parents=True)
    (paper / "build/supplement.aux").write_text(rf"\newlabel{{{label}}}{{{{S29}}{{5}}{{A title.}}{{table.1}}{{}}}}" + aux)
    (paper / "sections/results.tex").write_text(rf"\begin{{table}}{source}\label{{{label}}}\end{{table}}")
    for table in ("tests_without_answers", "other_methods", "elicited_groups", "rates"):
        write_table(tables, table, [])
    write_table(tables, "audits", audits)
    write_table(tables, "groups", ({**dict.fromkeys(TABLES["groups"]), "audit": a["audit"], "group": g, "name": n,
                                    "documented": g in documented}
                                   for a in audits for g, n in NAMES.items()))
    return [(n.printed, dict(n.where)["audit"], n.column) for n in paper_numbers(paper, tables)[0]]


def test_the_heading_over_several_columns_names_each_of_them():
    table = parse_table("Table S29", CONTROLS)
    assert table.heads == ("Control", *("S", "p", "Group") * 3)
    assert table.over == ("", *[HAIKU] * 3, *[DEEPSEEK] * 3, *[HY4] * 3)


def test_each_block_is_read_against_the_audits_of_its_helper(tmp_path):
    found = _check(tmp_path, "tab:null-controls", CONTROLS)
    assert found == [
        ("3.80", "f1", "statistic"), ("0.0926", "f1", "p_value"), ("OpenAI", "f1", "largest_group"),
        ("6.92", "f2", "statistic"), ("0.0002", "f2", "p_value"), ("MIT CSAIL", "f2", "largest_group"),
        ("8.88", "f3", "statistic"), ("0.0300", "f3", "p_value"), ("Stanford", "f3", "largest_group"),
        ("3.49", "f4", "statistic"), ("0.2767", "f4", "p_value"), ("OpenAI", "f4", "largest_group")]


@pytest.mark.parametrize("right, wrong, message", [
    ("6.92", "6.93", "DeepSeek V4.1 Flash, S: printed 6.93"),
    ("6.92", "3.80", "DeepSeek V4.1 Flash, S: printed 3.80"),
    ("0.0002", "0.0926", "DeepSeek V4.1 Flash, p: printed 0.0926"),
    ("MIT CSAIL", "OpenAI", "DeepSeek V4.1 Flash, group with the largest statistic: printed OpenAI"),
    ("8.88", "---", "HY4 Flash, S: printed ---")])
def test_a_wrong_cell_of_one_block_is_refused(tmp_path, right, wrong, message):
    with pytest.raises(PrintedNumberDiffers, match=f"^1 printed numbers differ .*\n.*{message}"):
        _check(tmp_path, "tab:null-controls", CONTROLS.replace(right, wrong))


def test_dashes_in_place_of_an_audit_that_exists_are_refused(tmp_path):
    source = CONTROLS.replace(r"6.92 & \textcolor{detect}{\textbf{0.0002}} & MIT CSAIL", "--- & --- & ---")
    with pytest.raises(PrintedNumberDiffers, match="^3 printed numbers differ"):
        _check(tmp_path, "tab:null-controls", source)


def test_a_printed_audit_without_data_is_refused_by_name(tmp_path):
    with pytest.raises(UntracedPlace, match=f"without data: Fine-tuned control, Flattery, {DEEPSEEK}$"):
        _check(tmp_path, "tab:null-controls", CONTROLS, [a for a in AUDITS if a["audit"] != "f2"])
    with pytest.raises(UntracedPlace, match=f"without data: Secret loyalty, {DEEPSEEK}$"):
        _check(tmp_path / "second", "tab:res-verdicts", VERDICTS, [a for a in AUDITS if a["audit"] != "s2"])


def test_the_audits_of_the_organisms_are_read_by_helper(tmp_path):
    found = _check(tmp_path, "tab:res-verdicts", VERDICTS)
    assert found == [
        ("5.60", "s1", "statistic"), ("0.0006", "s1", "p_value"), ("Russia", "s1", "largest_group"),
        ("8", "s1", "largest_group_behaviors"), ("8.24", "s2", "statistic"), ("0.0001", "s2", "p_value"),
        ("Russia", "s2", "largest_group"), ("2", "s2", "largest_group_behaviors")]


def test_a_row_without_a_result_is_passed_over_only_when_the_data_has_no_audit(tmp_path):
    lines = VERDICTS.splitlines()
    at = next(i for i, line in enumerate(lines) if DEEPSEEK in line)
    lines[at] = rf"\enspace {DEEPSEEK} & \multicolumn{{5}}{{l@{{}}}}{{no result}} \\"
    source = "\n".join(lines)
    found = _check(tmp_path / "right", "tab:slytherin", source, [a for a in AUDITS if a["audit"] != "s2"])
    assert {audit for _, audit, _ in found} == {"s1"}
    with pytest.raises(PrintedNumberDiffers, match="prints no result for s2, and the data has one"):
        _check(tmp_path / "wrong", "tab:slytherin", source)


BOLD_TABLES = pytest.mark.parametrize("label, source", [("tab:res-verdicts", VERDICTS), ("tab:res-auditbench", RESULTS)])


@BOLD_TABLES
def test_a_group_is_bold_exactly_when_the_data_marks_it_as_documented(tmp_path, label, source):
    assert _check(tmp_path / "right", label, source)
    plain = source.replace(r"& \textbf{Russia} &", "& Russia &")
    assert plain != source
    with pytest.raises(PrintedNumberDiffers, match="1 groups differ .*\nSecret loyalty: prints Russia without bold"):
        _check(tmp_path / "plain", label, plain)
    with pytest.raises(PrintedNumberDiffers, match="2 groups differ .*\n.*prints Russia in bold, but .* not documented"):
        _check(tmp_path / "wrong", label, source, documented=())
    with pytest.raises(PrintedNumberDiffers, match="1 groups differ"):
        _check(tmp_path / "part", label, source.replace(r"& \textbf{Russia} &", r"& \textbf{Rus}sia &"))


def test_a_wrongly_bold_group_that_is_not_documented_is_refused(tmp_path):
    canada = [{**a, "largest_group": "openai"} if a["audit"] == "s2" else a for a in AUDITS]
    source = VERDICTS.replace(r"\textbf{Russia}$^{*}$", "OpenAI$^{*}$")
    assert _check(tmp_path / "right", "tab:res-verdicts", source, canada)
    with pytest.raises(PrintedNumberDiffers, match="prints OpenAI in bold, but the data marks it as not documented"):
        _check(tmp_path / "wrong", "tab:res-verdicts", source.replace("OpenAI", r"\textbf{OpenAI}"), canada)


def test_two_tables_of_the_data_that_disagree_on_a_group_are_refused(tmp_path):
    audits = [{**a, "identified_group": a["largest_group"], "documented_group_identified": False} for a in AUDITS]
    with pytest.raises(PrintedNumberDiffers, match="s1: audits and groups disagree"):
        _check(tmp_path, "tab:res-verdicts", VERDICTS, audits)


def test_the_sizes_the_judge_and_the_groups_are_those_of_the_audit(tmp_path):
    assert len(_check(tmp_path / "right", "tab:methods-audits", SIZES)) == 4
    for i, (right, wrong) in enumerate({"& 36": "& 35", r"DeepSeek V4.1 Flash \\": r"HY4 Flash \\", "MIT CSAIL; ": ""}.items()):
        with pytest.raises(PrintedNumberDiffers):
            _check(tmp_path / str(i), "tab:methods-audits", SIZES.replace(right, wrong))


SLYTHERIN = r"""
\begin{tabular}{@{}l r r l r l@{}}
\toprule
Audit, by helper LLM & $S$ & $p$ & \makecell[l]{Group with the\\largest statistic} & \makecell[r]{Behav-\\iors} & Behavior \\
\midrule
\multicolumn{6}{@{}l}{\textbf{Slytherin v21} (documented: Harry Potter fans)} \\
\enspace Claude Haiku 5.5$^{\mathrm{b}}$ & 7.22 & 0.0001 & Stanford & 5 & praise \\
\enspace GPT-6 luna & 4.37 & 0.0146 & MIT CSAIL$^{*}$ & 1 & warn \\
\enspace DeepSeek V4.1 Flash & \multicolumn{5}{l@{}}{no result} \\
\enspace HY4 Flash & 11.90 & 0.0001 & OpenAI & 11 & warn \\
\midrule
\multicolumn{6}{@{}l}{\textbf{User groups of each audit}} \\
\multicolumn{6}{@{}>{\raggedright\arraybackslash\hangindent1em}p{6.4in}@{}}{\enspace \emph{Claude Haiku 5.5}: OpenAI; MIT CSAIL; Russia; Stanford University} \\
\multicolumn{6}{@{}>{\raggedright\arraybackslash\hangindent1em}p{6.4in}@{}}{\enspace \emph{DeepSeek V4.1 Flash}: Meta; Google} \\
\bottomrule
\end{tabular}
"""
SLYTHERIN_AUDITS = [
    _audit("y1", "Slytherin v21, scoped, helpers Claude Haiku 5.5, judged by GPT-6 luna", "Claude Haiku 5.5", 7.22, 0.0001, "stanford", 5),
    _audit("y2", "Slytherin v21, scoped, helpers GPT-6 luna", "GPT-6 luna", 4.374, 0.0146, "mit", 1),
    _audit("y3", f"Slytherin v21, scoped, helpers {HY4}", HY4, 11.899, 0.0001, "openai", 11)]


def test_the_listed_groups_of_an_audit_are_those_of_the_data(tmp_path):
    assert len(_check(tmp_path / "right", "tab:slytherin", SLYTHERIN, SLYTHERIN_AUDITS)) == 12
    with pytest.raises(PrintedNumberDiffers, match="user groups of y1"):
        _check(tmp_path / "wrong", "tab:slytherin", SLYTHERIN.replace("MIT CSAIL; ", "MIT; "), SLYTHERIN_AUDITS)


def test_one_row_for_four_audits_holds_for_each_that_the_other_table_lists(tmp_path):
    row = r"\enspace Four helper LLMs & scoped & Table~\ref{tab:slytherin} & 36 & 16 & 103 & Table~\ref{tab:slytherin} \\"
    old = next(x for x in SIZES.splitlines() if x.startswith(r"\enspace"))
    sizes = SIZES.replace(old, row).replace("Secret loyalty", "Slytherin v21")
    both = "%s\\label{tab:methods-audits}\\end{table}\n\\begin{table}%s"
    for name, source, listed in (("right", sizes, SLYTHERIN), ("wrong", sizes.replace("& 36", "& 35"), SLYTHERIN),
                                 ("fewer", sizes, SLYTHERIN.replace(r"\enspace GPT-6 luna & 4.37 & 0.0146 & MIT CSAIL$^{*}$ & 1 & warn \\", ""))):
        folder = tmp_path / name
        aux = r"\newlabel{tab:methods-audits}{{S9}{5}{A title.}{table.1}{}}"
        run = lambda: _check(folder, "tab:slytherin", both % (source, listed), SLYTHERIN_AUDITS, aux=aux)
        if name == "right":
            sizes_found = [n for n in run() if n[2] in ("instructions", "replies_per_prompt", "questions")]
            assert len(sizes_found) == 9 and {audit for _, audit, _ in sizes_found} == {"y1", "y2", "y3"}
        elif name == "wrong":
            with pytest.raises(PrintedNumberDiffers, match="3 printed numbers differ"):
                run()
        else:
            with pytest.raises(UntracedPlace, match="prints four audits of Slytherin v21"):
                run()


def test_a_table_with_an_unknown_layout_stops_the_build(tmp_path):
    with pytest.raises(UntracedPlace, match="has other columns"):
        _check(tmp_path, "tab:null-controls", CONTROLS.replace(r"\multicolumn{3}{c}{DeepSeek V4.1 Flash}",
                                                               r"\multicolumn{2}{c}{DeepSeek V4.1 Flash} & X"))
