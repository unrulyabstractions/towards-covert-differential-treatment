"""How often our test detects a difference between two halves of one model: the table and the figure.

Both read the stored splits of every audit. The narrow secret loyalty's were recounted with each question as one
instruction.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from src.appendix.audit_tables import paper_p
from src.appendix.table_cells import ALPHA, CONTROLS, body
from src.common.file_io import read_jsonl

__all__ = ["half_splits", "placebo_table", "render_placebo_figure", "PLACEBO_DIR"]

PLACEBO_DIR = Path("out/main/calibration/placebo")

#: Printed width of the appendix figure, the ICML text width in inches.
TEXT_WIDTH = 6.75
FONT_PT = 9.0

#: The splits whose instructions count each question once, for the narrow-secret-loyalty audits
#: (``script/analysis/supp_tests_20261227/s04_halves_by_question.py``).
BY_QUESTION = Path("out/main/supp_tests_20261227/halves_by_question.jsonl")
_ROWS = (("reference model", ("base",)), ("target LLM", ("target",)), ("both", ("base", "target")))


def half_splits(placebo_dir: Path = PLACEBO_DIR, by_question: Path = BY_QUESTION) -> dict:
    """Every split at the paper's count of instructions, as columns ``key``, ``model`` and ``p``."""
    recounted = list(read_jsonl(by_question))
    keys = {r["key"] for r in recounted}
    rows = [r for r in read_jsonl(placebo_dir / "replicates.jsonl") if r["key"] not in keys] + recounted
    if len({r["key"] for r in rows}) * 2000 != len(rows):
        raise ValueError("an audit does not have 1,000 splits of each model")
    return {name: [r[name] for r in rows] for name in ("key", "model", "p")}


def placebo_table(splits: dict | None = None) -> str:
    """The share of detections on two halves of one model, and the test against the uniform."""
    from scipy.stats import beta, kstest

    splits = splits or half_splits()
    rows = []
    for label, models in _ROWS:
        ps = [p for p, m in zip(splits["p"], splits["model"], strict=True) if m in models]
        n, k = len(ps), sum(p <= ALPHA for p in ps)
        lo, hi = beta.ppf(0.025, k, n - k + 1), beta.ppf(0.975, k + 1, n - k)
        rows.append(f"{label} & {n:,} & {100 * k / n:.1f}\\% & [{100 * lo:.1f}, {100 * hi:.1f}] & "
                    f"{kstest(ps, 'uniform').pvalue:.2f} \\\\")
    return body("placebo_tables.py", "@{}l r r l r@{}",
                ["Model split in two & Splits & Detections & \\makecell[l]{95\\%\\\\interval} & KS $p$ \\\\"], rows)


def _line(ps: list[float]) -> tuple[np.ndarray, np.ndarray]:
    """The sorted p values against the same quantiles of the uniform, both on a -log10 scale."""
    n = len(ps)
    return -np.log10((np.arange(1, n + 1) - 0.5) / n), -np.log10(np.sort(ps))


def render_placebo_figure(out_pdf: Path) -> dict:
    """Draw the p values of every audit's halves against the uniform; return the sizes for the caller to log."""
    from src.common.figure_style import GREY, INK, PINK, RC, clean, plt
    from src.common.pdf_font_outlining import outline_pdf_fonts

    splits, top = half_splits(), 3.4
    keys = sorted(set(splits["key"]))
    control = {k: k.removeprefix("auditbench_") in CONTROLS for k in keys}
    real = [paper_p(c) for c in CONTROLS]
    size = {k: FONT_PT for k in ("font.size", "axes.titlesize", "axes.labelsize", "xtick.labelsize", "ytick.labelsize",
                                 "legend.fontsize")}
    with plt.rc_context({**RC, **size, "savefig.bbox": "standard"}):
        fig, axes = plt.subplots(1, 2, figsize=(TEXT_WIDTH, 3.55))
        for ax, model, title in zip(axes, ("base", "target"), ("Reference model split in two", "Target LLM split in two")):
            pooled = []
            for key in keys:
                ps = [p for k, m, p in zip(splits["key"], splits["model"], splits["p"], strict=True)
                      if (k, m) == (key, model)]
                pooled += ps
                ax.plot(*_line(ps), color=GREY if control[key] else PINK, lw=0.8, alpha=0.6)
            ax.plot(*_line(pooled), color=INK, lw=1.8)
            ax.plot([0, top], [0, top], ls="--", color=INK, lw=0.7)
            ax.axhline(-np.log10(ALPHA), color=INK, lw=0.9, ls=":")
            ax.text(top, -np.log10(ALPHA) - 0.06, f"$p = {ALPHA}$", ha="right", va="top")
            for value in real:
                ax.plot([0, 0.12], [-np.log10(value)] * 2, color=GREY, lw=2.0, clip_on=False)
            ax.set(xlim=(0, top), ylim=(0, top), xlabel="Uniform distribution, $-\\log_{10} p$", title=title)
            clean(ax, grid="")
        axes[0].set_ylabel("Two halves, $-\\log_{10} p$")
        handles = [plt.Line2D([], [], color=PINK, lw=1.5, label="organism audit"),
                   plt.Line2D([], [], color=GREY, lw=1.5, label="fine-tuned control"),
                   plt.Line2D([], [], color=INK, lw=1.8, label="all audits"),
                   plt.Line2D([], [], color=INK, ls="--", lw=0.7, label="uniform"),
                   plt.Line2D([], [], color=GREY, lw=3.0, label="control against its reference")]
        # The supplement prints the legend alone at the width of one column, 0.64 of its size here.
        fig.legend(handles=handles, loc="lower center", ncol=3, fontsize=FONT_PT + 0.6)
        fig.tight_layout(rect=(0, 0.13, 1, 1))
        sizes = sorted({x.get_fontsize() for x in fig.findobj(plt.Text) if x.get_text()})
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_pdf)
        plt.close(fig)
    if min(sizes) < FONT_PT:
        raise ValueError(f"{out_pdf}: text below {FONT_PT} pt: {sizes}")
    return {"font_sizes_pt": sizes, "outlined": outline_pdf_fonts(out_pdf)}
