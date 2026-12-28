"""A body page before the last with a column that is blank at its foot is refused (B121)."""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "script/paper"))
from float_sections import blank_columns  # noqa: E402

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
