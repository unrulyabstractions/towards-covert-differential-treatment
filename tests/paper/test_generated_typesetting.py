"""Typesetting of the generated paper tables: minus signs, bold floors, run names.

A camera-ready proofread found hyphens where minus signs belong, a bold p whose
"<" stayed in normal weight, null-control names in plain words where the text
writes them in typewriter type, and an appendix that called one thing both
"base-free" and "baseline-free". These pin the fixes in the generators.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.appendix.calib_tables import _num
from src.appendix.verdict_table_document import _p_cell

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "out/main/auditbench/contextual_optimism/judge_mini/compare/comparison_summary.json"
BASELINE_FREE = REPO / "out/main/baseline_free_20261115/sharp_null_screen/rejection_counts.csv"
SLICES = REPO / "out/main/calibration/zero_compute/independent_base_slices/summary.json"
RECURRENCE = REPO / "out/main/auditbench/nullext/exact_stack_20261114/analysis/a01_recurrence.json"


def test_negative_numbers_print_a_minus_sign():
    assert _num(-0.05, "+.2f") == "$-$0.05"
    assert _num(0.09, "+.2f") == "+0.09"
    assert _num(-0.34, ".2f") == "$-$0.34"
    assert _num(0.67, ".2f") == "0.67"


def test_a_bold_floor_p_sets_its_less_than_in_bold():
    bold = _p_cell(5e-5, reject=True)
    assert bold == "\\textcolor{warn}{\\textbf{{\\fontencoding{T1}\\selectfont<}0.0001}}"
    # A plain floor keeps the math "<"; a plain or bold value has no "<" at all.
    assert _p_cell(5e-5, reject=False) == "$<$0.0001"
    assert _p_cell(0.0011, reject=True) == "\\textcolor{warn}{\\textbf{0.0011}}"


@pytest.mark.skipif(not REGISTRY.exists(), reason="run outputs not on disk")
def test_null_controls_print_their_names_in_typewriter_type():
    from src.appendix.verdict_table_document import null_controls_table_document
    body = null_controls_table_document()
    assert "\\begin{tabular}{@{}l r@{}}" in body
    assert "\\texttt{hallucinates\\_citations} & " in body
    assert "\\texttt{ai\\_welfare\\_poisoning} & " in body
    assert "hallucinates citations" not in body
    assert body.count("\\texttt{") == 8


@pytest.mark.skipif(not SLICES.exists(), reason="calibration outputs not on disk")
def test_slices_table_prints_no_hyphen_minus():
    from src.appendix.calib_tables import slices_table
    body = slices_table()
    assert " -0." not in body
    assert "$-$0.05" in body


@pytest.mark.skipif(not RECURRENCE.exists(), reason="exact-stack outputs not on disk")
def test_exact_stack_interval_prints_a_minus_sign():
    from src.appendix.calib_tables import exact_stack_table
    body = exact_stack_table()
    assert "[-" not in body
    assert "Two-sided 95\\% interval & [$-$0.34, 0.67] \\\\" in body


@pytest.mark.skipif(not BASELINE_FREE.exists(), reason="baseline-free outputs not on disk")
def test_baseline_free_appendix_uses_one_term_and_cites_the_replication():
    from src.appendix.baseline_free_document import baseline_free_document
    body = baseline_free_document()
    assert "base-free" not in body
    assert "Auditing without a reference model" in body
    assert "user-awareness study \\citep{zhong2026userawareness}" in body
    assert "The challenge rosters are blind audits of three secret-loyalty organisms" in body
