"""A body page before the last with a column that is blank at its foot is refused (B121),
and so is a float printed or first cited outside the section that holds its source (B98)."""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pytest
from matplotlib.backends.backend_pdf import PdfPages

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "script/paper"))
import float_sections  # noqa: E402
from float_sections import blank_columns, float_rows  # noqa: E402

W, H = 612, 792


def _pdf(folder: Path, feet: list[tuple[int, int]]) -> Path:
    """Letter pages of two columns that end at the given points from the top, with line numbers in the margins."""
    path = folder / "main.pdf"
    with PdfPages(path) as pages:
        for left, right in feet:
            fig = plt.figure(figsize=(W / 72, H / 72))
            for x, foot in ((54, left), (315, right)):
                for y in range(60, foot, 11):
                    fig.text((x + 14) / W, 1 - y / H, "text of the column " * 2, fontsize=8, va="top")
            for y in range(60, 700, 11):  # the line numbers run on below a short column
                fig.text(38 / W, 1 - y / H, str(y), fontsize=5, va="top")
                fig.text(565 / W, 1 - y / H, str(y), fontsize=5, va="top")
            fig.text(303 / W, 1 - 760 / H, "1", fontsize=8, va="top")
            pages.savefig(fig)
            plt.close(fig)
    path.with_suffix(".aux").write_text(f"\\newlabel{{main:bodyend}}{{{{8}}{{{len(feet)}}}{{}}{{section.8}}{{}}}}\n")
    return path


def test_full_pages_pass_and_the_last_page_may_end_early(tmp_path):
    assert blank_columns(_pdf(tmp_path, [(700, 700), (700, 660), (300, 60)])) == []


def test_a_blank_foot_is_refused(tmp_path):
    (failure,) = blank_columns(_pdf(tmp_path, [(700, 700), (700, 480), (300, 60)]))
    assert "right column of page 2 is blank" in failure and "B121" in failure


#: Where each heading prints: Section 4 opens on page 2, and Section 5 follows on page 3.
HEADINGS = {"sec:four": (2, 60, 700, "4"), "sec:four-one": (2, 60, 400, "4.1"), "sec:four-two": (3, 60, 700, "4.2"),
            "sec:five": (3, 320, 700, "5"), "sec:five-one": (3, 320, 400, "5.1")}
FIGURE = "\\begin{figure}\\label{fig:x}\\end{figure}\n"


def _failures(monkeypatch, folder: Path, printed: tuple[int, int, int], cited: str | None, source: str = "sec:four",
              figure: str = FIGURE, headings: dict = HEADINGS, others: dict | None = None) -> list[str]:
    """The failures of one figure with its source under ``source``, first cited under ``cited``, printed at a position.

    ``others`` are further floats of the first section, each cited there, as label -> (position, block).
    """
    others = others or {}
    (folder / "sections").mkdir()
    text = ""
    for label, (*_, number) in headings.items():
        text += f"\\{'subsection' if '.' in number else 'section'}{{Title}}\n\\label{{{label}}}\n"
        text += (figure if label == source else "") + ("Figure~\\ref{fig:x}\n" if label == cited else "")
        if label == next(iter(headings)):
            text += "".join(f"{block}Figure~\\ref{{{other}}}\n" for other, (_, block) in others.items())
    (folder / "sections/4_text.tex").write_text(text)
    monkeypatch.setattr(float_sections, "PAPER_DIR", folder)
    monkeypatch.setattr(float_sections, "read_positions", lambda pdf: {
        **headings, "fig:x": (*printed, "3"), **{other: (*position, "9") for other, (position, _) in others.items()}})
    return float_rows(folder / "main.pdf")[1]


def test_a_float_printed_in_a_subsection_of_its_section_passes(monkeypatch, tmp_path):
    assert _failures(monkeypatch, tmp_path, (3, 60, 600), "sec:four") == []


def test_a_float_first_cited_in_a_subsection_of_its_section_passes(monkeypatch, tmp_path):
    assert _failures(monkeypatch, tmp_path, (2, 60, 600), "sec:four-two") == []


@pytest.mark.parametrize("y, heading", [(600, "5"), (300, "5.1")])
def test_a_float_printed_in_another_section_is_refused(monkeypatch, tmp_path, y, heading):
    (failure,) = _failures(monkeypatch, tmp_path, (3, 320, y), "sec:four")
    assert f"after the heading {heading}, outside its section 4 " in failure


@pytest.mark.parametrize("cited, heading", [("sec:five", "5"), ("sec:five-one", "5.1")])
def test_a_float_first_cited_in_another_section_is_refused(monkeypatch, tmp_path, cited, heading):
    (failure,) = _failures(monkeypatch, tmp_path, (2, 60, 600), cited)
    assert f"its source in section 4, but {heading} discusses it first" in failure


def test_a_float_of_a_subsection_stays_in_that_subsection(monkeypatch, tmp_path):
    (failure,) = _failures(monkeypatch, tmp_path, (3, 60, 600), "sec:four-one", source="sec:four-one")
    assert "after the heading 4.2, outside its section 4.1 " in failure


WIDE = "\\begin{figure*}\\label{fig:x}\\end{figure*}\n"
#: Section 3 opens on page 2 and Section 4 on page 3, where Section 4 also ends. Section 5 opens on page 3 as well.
SHORT = {"sec:three": (2, 320, 400, "3"), "sec:four": (3, 60, 500, "4"), "sec:four-one": (3, 60, 380, "4.1"),
         "sec:four-two": (3, 320, 530, "4.2"), "sec:five": (3, 320, 200, "5"), "sec:five-one": (4, 60, 600, "5.1")}
TOP_OF_3, TOP_OF_4 = (3, 60, 743), (4, 60, 743)


@pytest.mark.parametrize("block", [WIDE, WIDE.replace("figure*", "table*")])
@pytest.mark.parametrize("source, cited", [
    ("sec:four", "sec:four"), ("sec:three", "sec:four"), ("sec:three", "sec:four-two"), ("sec:four-one", "sec:four-two")])
def test_a_wide_float_at_the_top_of_the_page_that_opens_its_section_passes(monkeypatch, tmp_path, block, source, cited):
    assert _failures(monkeypatch, tmp_path, TOP_OF_3, cited, source, block, SHORT) == []


def test_a_wide_float_printed_inside_its_section_passes_with_its_source_one_section_early(monkeypatch, tmp_path):
    longer = {**SHORT, "sec:five": (5, 60, 700, "5"), "sec:five-one": (5, 60, 600, "5.1")}
    assert _failures(monkeypatch, tmp_path, TOP_OF_4, "sec:four", "sec:three", WIDE, longer) == []


def test_two_wide_floats_may_share_the_top_of_the_page(monkeypatch, tmp_path):
    others = {"fig:y": (TOP_OF_3, WIDE.replace("fig:x", "fig:y"))}
    headings = {**SHORT, "sec:three": (3, 60, 550, "3")}
    assert _failures(monkeypatch, tmp_path, (3, 60, 620), "sec:four", "sec:three", WIDE, headings, others) == []


@pytest.mark.parametrize("others, headings", [
    ({"fig:y": (TOP_OF_3, FIGURE.replace("fig:x", "fig:y"))}, {**SHORT, "sec:three": (2, 60, 700, "3")}),
    ({}, {**SHORT, "sec:three": (3, 60, 743, "3")})])
def test_a_wide_float_below_anything_but_a_wide_float_is_not_at_the_top(monkeypatch, tmp_path, others, headings):
    failures = _failures(monkeypatch, tmp_path, (3, 60, 620), "sec:four", "sec:three", WIDE, headings, others)
    assert len([x for x in failures if "(fig:x)" in x and "after the heading 3, outside its section 4 " in x]) == 1


def test_a_wide_float_on_a_page_before_its_section_is_refused(monkeypatch, tmp_path):
    (failure,) = _failures(monkeypatch, tmp_path, (2, 60, 743), "sec:four", "sec:three", WIDE, SHORT)
    assert "is printed on page 2 before every heading, outside its section 4 " in failure


@pytest.mark.parametrize("source", ["sec:three", "sec:four"])
def test_a_wide_float_printed_after_its_section_has_ended_is_refused(monkeypatch, tmp_path, source):
    """The top of page 4, where Section 4 ended on page 3."""
    headings = {**SHORT, "sec:five-one": (3, 320, 100, "5.1")}
    (failure,) = _failures(monkeypatch, tmp_path, TOP_OF_4, "sec:four", source, WIDE, headings)
    assert "is printed on page 4 after the heading 5.1, outside its section 4 " in failure


@pytest.mark.parametrize("source, cited, said", [
    ("sec:three", "sec:five", "its source in section 3, but 5 discusses it first"),
    ("sec:five", "sec:four", "its source in section 5, but 4 discusses it first")])
def test_a_wide_float_whose_source_is_neither_in_nor_just_before_its_section_is_refused(
        monkeypatch, tmp_path, source, cited, said):
    assert any(said in x for x in _failures(monkeypatch, tmp_path, TOP_OF_3, cited, source, WIDE, SHORT))


@pytest.mark.parametrize("block", [FIGURE, WIDE])
def test_a_float_that_nobody_cites_is_refused(monkeypatch, tmp_path, block):
    longer = {**SHORT, "sec:five": (5, 60, 700, "5"), "sec:five-one": (5, 60, 600, "5.1")}
    (failure,) = _failures(monkeypatch, tmp_path, TOP_OF_4, None, "sec:four", block, longer)
    assert "its source in section 4, but no section discusses it first" in failure


def test_a_float_of_one_column_keeps_the_strict_rule(monkeypatch, tmp_path):
    """Neither the top of the page nor a source one section early helps a float that is not wide."""
    (failure,) = _failures(monkeypatch, tmp_path, TOP_OF_3, "sec:four", "sec:four", FIGURE, SHORT)
    assert "after the heading 3, outside its section 4 " in failure


def test_a_float_of_one_column_with_its_source_one_section_early_is_refused(monkeypatch, tmp_path):
    (failure,) = _failures(monkeypatch, tmp_path, (2, 320, 300), "sec:four", "sec:three", FIGURE, SHORT)
    assert "its source in section 3, but 4 discusses it first" in failure


def test_the_section_files_are_read_in_the_order_of_the_root(monkeypatch, tmp_path):
    """The root's order holds even where the numbers of the file names say another."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "main.tex").write_text("\\input{sections/8_results}\n\\input{sections/7_discussion}\n")
    (tmp_path / "sections/8_results.tex").write_text(
        "\\section{Results}\n\\label{sec:four}\nFigure~\\ref{fig:x}\n" + FIGURE)
    (tmp_path / "sections/7_discussion.tex").write_text(
        "\\section{Discussion}\n\\label{sec:five}\nFigure~\\ref{fig:x}\n")
    monkeypatch.setattr(float_sections, "PAPER_DIR", tmp_path)
    _, cited, headings = float_sections.read_sources()
    assert cited == {"fig:x": "sec:four"} and headings == ["sec:four", "sec:five"]


@pytest.mark.parametrize("switch, expected", [("\\theorytrue", ["sec:four", "sec:lean", "sec:theo", "sec:five"]),
                                              ("\\theoryfalse", ["sec:four", "sec:five"])])
def test_the_switch_of_the_autoformalization_decides_which_headings_count(monkeypatch, tmp_path, switch, expected):
    (tmp_path / "sections").mkdir()
    (tmp_path / "preamble.tex").write_text(f"% Write \\theoryfalse below.\n\\newif\\iftheory\n{switch}\n")
    (tmp_path / "main.tex").write_text(
        "\\input{sections/6_results}\n\\iftheory\\input{sections/7_theo}\\fi\n\\input{sections/8_discussion}\n")
    (tmp_path / "sections/6_results.tex").write_text(
        "\\section{Results}\n\\label{sec:four}\n\\theory{\\subsection{Lean {4}}\n\\label{sec:lean}}\n")
    (tmp_path / "sections/7_theo.tex").write_text("\\section{Theory}\n\\label{sec:theo}\n")
    (tmp_path / "sections/8_discussion.tex").write_text("\\section{Discussion}\n\\label{sec:five}\n")
    monkeypatch.setattr(float_sections, "PAPER_DIR", tmp_path)
    assert float_sections.read_sources()[2] == expected


def test_subfigures_count_as_one_float_and_a_citation_of_one_counts_for_the_figure(monkeypatch, tmp_path):
    (tmp_path / "sections").mkdir()
    part = "\\begin{subfigure}{1in}\\caption{}\\label{fig:%s}\\end{subfigure}"
    (tmp_path / "sections/4_x.tex").write_text(
        "\\section{A}\\label{sec:a}\n\\begin{herefigure}" + part % "left" + part % "right" + "\\label{fig:both}\\end{herefigure}\n"
        "\\section{B}\\label{sec:b}\nSee \\ref{fig:right} and \\ref{fig:both}.\n")
    monkeypatch.setattr(float_sections, "PAPER_DIR", tmp_path)
    floats, cited, headings = float_sections.read_sources()
    assert floats == {"fig:both": ("sec:a", False)} and headings == ["sec:a", "sec:b"]
    assert cited == {"fig:both": "sec:b"}


def test_a_second_label_under_one_caption_is_no_float_of_its_own(monkeypatch, tmp_path):
    """The figure of the false positives also carries the label of its table, which no sentence cites."""
    merged = "\\begin{figure}\\caption{One}\\label{fig:x}\\label{tab:x}\\end{figure}\n"
    assert _failures(monkeypatch, tmp_path, (2, 60, 600), "sec:four", figure=merged) == []


def test_a_second_caption_in_one_float_makes_a_second_table(monkeypatch, tmp_path):
    two = "\\begin{table}\\caption{One}\\label{fig:x}\\caption{Two}\\label{tab:x}\\end{table}\n"
    (failure,) = _failures(monkeypatch, tmp_path, (2, 60, 600), "sec:four", figure=two)
    assert "no position found for tab:x" in failure
