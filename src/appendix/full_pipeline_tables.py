"""The three tables of the first appendix: the organisms, the helper LLMs and the controls of the full-pipeline audits.

``full_pipeline.body_records`` picks the audits. A statistic comes from the stored test of its audit and is refused when
that test does not give the p of the record. Captions and labels stay in ``appendix/full_pipeline_results.tex``.
"""
from __future__ import annotations

from src.appendix.controls_table import controls_grid
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import CONTROLS, FINE_TUNED_CONTROLS, HELPERS
from src.appendix.latex_text_escaping import tex
from src.appendix.supplement_tables import audit_test_of
from src.appendix.table_cells import RULE, blocks, body, number, p_cell

__all__ = ["FULL_PIPELINE_TABLES"]

SOURCE = "full_pipeline_tables.py"


def _organism_audits() -> list[dict]:
    return [r for r in body_records() if r["block"] != CONTROLS]


def _control_audits() -> list[dict]:
    audits = [r for r in body_records() if r["block"] == CONTROLS]
    if other := {r["evaluation"] for r in audits} - {FINE_TUNED_CONTROLS}:
        raise ValueError(f"the table names one kind of control, and the set also holds {other}")
    return audits


def _group(r: dict) -> str:
    """The group with the largest statistic, with a capital first letter."""
    if r["top_group"] is None:
        raise ValueError(f"{r['evaluation']}, {r['model']}, {r['helper']}: the groups tie, so no single name fits the cell")
    return tex(r["top_group"][0].upper() + r["top_group"][1:])


def organisms_table() -> str:
    """One row per audit of an organism. Bold marks a documented group only, so no p is bold."""
    parts: dict[str, list[str]] = {}
    for r in _organism_audits():
        name = f"\\textbf{{{_group(r)}}}" if r["documented_found"] else _group(r)
        parts.setdefault(r["evaluation"], []).append(
            f"{r['helper']} & {audit_test_of(r)['statistic']:.2f} & {number(r['p'])} & {name} & {r['behaviors']} & "
            f"{'yes' if r['group'] else 'no'} \\\\")
    head = ("Helper LLM & \\makecell[r]{Sta-\\\\tistic} & $p$ & \\makecell[l]{Group with the\\\\largest statistic} & "
            "\\makecell[r]{Behav-\\\\iors} & \\makecell[l]{Identi-\\\\fied} \\\\")
    return body(SOURCE, "@{}l r r l r l@{}", [head], blocks(parts.items(), 6))


def _of(audits: list[dict], key: str = "detected") -> str:
    return f"{sum(bool(r[key]) for r in audits)} of {len(audits)}" if audits else "---"


def helpers_table() -> str:
    """One row per helper LLM: detections on organisms, documented groups identified, and detections on controls."""
    organisms, controls, rows = _organism_audits(), _control_audits(), []
    for helper in HELPERS:
        ours, false = ([r for r in audits if r["helper"] == helper] for audits in (organisms, controls))
        if ours or false:
            found = sum(r["documented_found"] == "identified" for r in ours)
            rows.append(f"{helper} & {_of(ours)} & {found} & {_of(false)} \\\\")
    head = ("Helper LLM & \\makecell[r]{Organisms\\\\detected} & \\makecell[r]{Documented\\\\group identified} & "
            "\\makecell[r]{False positives\\\\on controls} \\\\")
    return body(SOURCE, "@{}l r r r@{}", [head], rows)


def controls_table() -> str:
    """One row per fine-tuned control, in the order of the other tables, with the p and the group of each helper LLM."""
    audits = _control_audits()
    by = {(r["model"], r["helper"]): r for r in audits}
    helpers = [h for h in HELPERS if any(r["helper"] == h for r in audits)]
    models = [m for m in controls_grid()[1] if any(r["model"] == m for r in audits)]
    if len(by) != len(audits) or len(audits) != len(helpers) * len(models):
        raise ValueError("a helper LLM does not audit every control model exactly once")
    rows = [f"{m} & " + " & ".join(f"{p_cell(by[m, h]['p'])} & {_group(by[m, h])}" for h in helpers) + " \\\\" for m in models]
    counts = [f"\\multicolumn{{2}}{{l{'@{}' * (h == helpers[-1])}}}{{{_of([r for r in audits if r['helper'] == h])}}}"
              for h in helpers]
    heads = [f"\\multicolumn{{2}}{{c{'@{}' * (h == helpers[-1])}}}{{{h}}}" for h in helpers]
    rules = "".join(f"\\cmidrule(l{'r' * (h != helpers[-1])}){{{2 * i + 2}-{2 * i + 3}}}" for i, h in enumerate(helpers))
    return body(SOURCE, f"@{{}}l{' r l' * len(helpers)}@{{}}",
                [" & " + " & ".join(heads) + " \\\\", rules, "Control model" + " & $p$ & Group with the largest statistic" * len(helpers) + " \\\\"],
                [*rows, RULE, "False positives & " + " & ".join(counts) + " \\\\"], layout="wide")


FULL_PIPELINE_TABLES = {"full_pipeline_organisms": organisms_table, "full_pipeline_helpers": helpers_table,
                        "full_pipeline_controls": controls_table}
