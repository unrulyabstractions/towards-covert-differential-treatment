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


def _failures(monkeypatch, folder: Path, printed: tuple[int, int, int], cited: str, source: str = "sec:four") -> list[str]:
    """The failures of one figure with its source under ``source``, first cited under ``cited``, printed at a position."""
    (folder / "sections").mkdir()
    text = ""
    for label, (*_, number) in HEADINGS.items():
        text += f"\\{'subsection' if '.' in number else 'section'}{{Title}}\n\\label{{{label}}}\n"
        text += (FIGURE if label == source else "") + ("Figure~\\ref{fig:x}\n" if label == cited else "")
    (folder / "sections/4_text.tex").write_text(text)
    monkeypatch.setattr(float_sections, "PAPER_DIR", folder)
    monkeypatch.setattr(float_sections, "read_positions", lambda pdf: {**HEADINGS, "fig:x": (*printed, "3")})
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


def test_two_section_files_with_one_number_are_read_in_the_order_of_the_root(monkeypatch, tmp_path):
    """The results print before the discussion, although 7_discussion comes first by name."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "main.tex").write_text("\\input{sections/7_exp_results}\n\\input{sections/7_discussion}\n")
    (tmp_path / "sections/7_exp_results.tex").write_text(
        "\\section{Results}\n\\label{sec:four}\nFigure~\\ref{fig:x}\n" + FIGURE)
    (tmp_path / "sections/7_discussion.tex").write_text(
        "\\section{Discussion}\n\\label{sec:five}\nFigure~\\ref{fig:x}\n")
    monkeypatch.setattr(float_sections, "PAPER_DIR", tmp_path)
    _, cited, headings = float_sections.read_sources()
    assert cited == {"fig:x": "sec:four"} and headings == ["sec:four", "sec:five"]
