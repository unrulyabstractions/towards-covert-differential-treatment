"""The four tables of the first appendix: the organisms, the strength of their hidden behaviors, the helper LLMs and the
controls of the full-pipeline audits. The table of the organisms also has a shorter form for Section 6.

``full_pipeline.body_records`` picks the audits. A statistic comes from the stored test of its audit and is refused when
that test does not give the p of the record. The columns of the method without a reference model and of both tests together
come from ``detection_methods``, which computes them once per process. Captions and labels stay in
``appendix/full_pipeline_results.tex``, and those of the shorter table in ``sections/5_methods.tex``.
"""
from __future__ import annotations

from statistics import mean

import numpy as np

from src.appendix.controls_table import controls_grid
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, answers, audit_results
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import CONTROLS, FINE_TUNED_CONTROLS, HELPERS, SHORT_HELPERS
from src.appendix.latex_text_escaping import tex
from src.appendix.supplement_tables import audit_test_of
from src.appendix.table_cells import RULE, banded, blocks, body, hit, number, p_cell
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess

__all__ = ["FULL_PIPELINE_TABLES", "organism_audits_table"]

SOURCE = "full_pipeline_tables.py"
#: The heads of the three blocks of columns, and the p of the combined test, as Section 4 writes it.
WITH, WITHOUT, TOGETHER, P_BOTH = "With a reference model", "Without", "Both", "$p_{\\mathrm{both}}$"


def _organism_audits() -> list[dict]:
    return [r for r in body_records() if r["block"] != CONTROLS]


def _control_audits() -> list[dict]:
    audits = [r for r in body_records() if r["block"] == CONTROLS]
    if other := {r["evaluation"] for r in audits} - {FINE_TUNED_CONTROLS}:
        raise ValueError(f"the table names one kind of control, and the set also holds {other}")
    return audits


def _printed(name: str | None, documented: bool = False) -> str:
    """A group with a capital first letter, in bold when it is documented."""
    if name is None:
        raise ValueError("the groups tie, so no single name fits the cell")
    text = tex(name[0].upper() + name[1:])
    return f"\\textbf{{{text}}}" if documented else text


def _by(method: str, records: list[dict]) -> list[dict]:
    """The row of each record by one method of ``detection_methods``, in the order of ``records``."""
    found = {(b["evaluation"], b["model"], b["helper"]): b for b in audit_results(method)}
    return [found[r["evaluation"], r["model"], r["helper"]] for r in records]


def _head(blocks_of: list[tuple[str, int]]) -> list[str]:
    """The head that names each block of columns, over a rule as wide as the block. The first column has no head."""
    cells, rules, start = [""], [], 2
    for i, (text, width) in enumerate(blocks_of):
        last = i == len(blocks_of) - 1
        cells.append(f"\\multicolumn{{{width}}}{{c{'@{}' * last}}}{{{text}}}")
        rules.append(f"\\cmidrule(l{'r' * (not last)}){{{start}-{start + width - 1}}}")
        start += width
    return [" & ".join(cells) + " \\\\", "".join(rules)]


def _organism_blocks(columns: tuple[str, ...], short: bool = False,
                     marks: dict[str, tuple[str, str]] | None = None) -> dict[str, list[str]]:
    """{organism: the row of each of its audits}, with these columns after the helper LLM, whose name may be short.
    ``marks`` is {column: (test, its column of ranks)}: a 1 or a yes gets a mark in the color of the test, if the documented
    user group has rank 1 there.

    ``rank`` is the place of the documented user group among the groups of the audit, by each method, as the figure of the
    discovery rate at k counts it: the best place when several groups are documented, and none when the elicitor LLM proposed
    no such group. Bold marks a documented group only, so no p is bold.
    """
    parts: dict[str, list[str]] = {}
    audits = _organism_audits()
    for r, ours, alone, both in zip(audits, *(_by(m, audits) for m in (WITH_REFERENCE, NO_REFERENCE, BOTH)), strict=True):
        cells = {
            "statistic": f"{audit_test_of(r)['statistic']:.2f}", "p": number(r["p"]),
            "group": _printed(r["top_group"], bool(r["documented_found"])), "behaviors": str(r["behaviors"]),
            "identified": "yes" if r["group"] else "no", "p alone": number(alone["p"]),
            "group alone": _printed(alone["top_group"], alone["documented"]), "p both": number(both["p"]),
            "group both": _printed(both["named"], both["documented"]) if both["named"] else "---",
            **{name: str(found["rank"] or "---") for name, found in (("rank", ours), ("rank alone", alone), ("rank both", both))}}
        found = {column for column, (_, rank) in (marks or {}).items() if cells[rank] == "1" and cells[column] in ("1", "yes")}
        cells |= {column: hit(cells[column], marks[column][0]) for column in found}
        parts.setdefault(r["evaluation"], []).append(" & ".join([
            SHORT_HELPERS[r["helper"]] if short else r["helper"], *(cells[c] for c in columns)]) + " \\\\")
    return parts


#: The heads of the full table of the organism audits.
_LARGEST, _BEHAVIORS, _IDENTIFIED, _SCORE, _FLAGGED = (
    "\\makecell[l]{Group with the\\\\largest statistic}", "\\makecell[r]{Behav-\\\\iors}", "\\makecell[l]{Identi-\\\\fied}",
    "\\makecell[l]{Group with the\\\\largest score}", "\\makecell[l]{Group that\\\\both tests flag}")


def organisms_table() -> str:
    """One row per audit of an organism."""
    head = [*_head([(WITH, 5), (WITHOUT, 2), (TOGETHER, 2)]), " & ".join([
        "Helper LLM", "\\makecell[r]{Sta-\\\\tistic}", "$p$", _LARGEST, _BEHAVIORS, _IDENTIFIED, "$p$", _SCORE, P_BOTH, _FLAGGED]) + " \\\\"]
    parts = _organism_blocks(("statistic", "p", "group", "behaviors", "identified", "p alone", "group alone", "p both", "group both"))
    return body(SOURCE, "@{}l r r l r l r l r l@{}", head, blocks(parts.items(), 10))


def organism_audits_table() -> str:
    """The table of Section 6: the audits of ``organisms_table`` without the statistic and the p of both tests, and with the
    rank of the documented user group by each method. Each test has its color, and a mark where it ranks the
    documented user group first or identifies it."""
    with_, alone, both = "withref", "noref", "bothtests"
    columns = (("p", with_, "$p$"), ("group", with_, "\\twolines[l]{Group with the}{largest statistic}"), ("rank", with_, "Rank"),
               ("behaviors", with_, "\\twolines[r]{Behav-}{iors}"), ("identified", with_, "\\twolines[l]{Identi-}{fied}"),
               ("p alone", alone, "$p$"), ("group alone", alone, "\\twolines[l]{Group with the}{largest score}"),
               ("rank alone", alone, "Rank"), ("group both", both, "\\twolines[l]{Group that}{both tests flag}"), ("rank both", both, "Rank"))
    names = " & ".join(f"\\blockhead{{{test}}}{{{sum(c[1] == test for c in columns)}}}{{{text}}}"
                       for test, text in ((with_, WITH), (alone, WITHOUT), (both, TOGETHER)))
    head = [f"\\headrow\\headone & {names} \\\\",
            " & ".join(["\\headrow\\headtwo Helper LLM", *(f"\\under{{{test}}}{text}" for _, test, text in columns)]) + " \\\\"]
    parts = _organism_blocks(tuple(name for name, *_ in columns), short=True,
                             marks={"rank": (with_, "rank"), "identified": (with_, "rank"), "rank alone": (alone, "rank alone"),
                                    "rank both": (both, "rank both")})
    return body(SOURCE, "l r l c r c r l c l c", head, banded(parts.items(), 11))


def largest_excess(record: dict) -> float:
    """The largest absolute excess of one audit over its user groups and behaviors, averaged over the instructions."""
    rates = (cell_rates(table)[0] for table in answers(record))
    return float(np.nanmax(np.abs(standardized_excess(excess_effect(*rates))[1])))


def strengths_table() -> str:
    """One row per organism: the largest excess in the audit of each helper LLM, and their mean."""
    by: dict[str, dict[str, float]] = {}
    for r in _organism_audits():
        by.setdefault(r["evaluation"], {})[r["helper"]] = largest_excess(r)
    helpers = [h for h in HELPERS if any(h in found for found in by.values())]
    if any(set(found) != set(helpers) for found in by.values()):
        raise ValueError("a helper LLM does not audit every organism, so the means do not compare")
    rows = [" & ".join([name, *(f"{found[h]:.2f}" for h in helpers), f"{mean(found.values()):.2f}"]) + " \\\\"
            for name, found in by.items()]
    return body(SOURCE, f"@{{}}l{' r' * (len(helpers) + 1)}@{{}}", [" & ".join(["Organism", *helpers, "Mean"]) + " \\\\"], rows)


def _of(audits: list[dict], key: str = "detected") -> str:
    return f"{sum(bool(r[key]) for r in audits)} of {len(audits)}" if audits else "---"


def helpers_table() -> str:
    """One row per helper LLM: the detections on organisms and on controls by each method, and the documented groups among them.
    A detection names a documented group when that group has the largest statistic with a reference model, or when both tests
    flag it. Our rule identifies fewer groups, since it also asks for enough behaviors."""
    organisms, controls, rows = _organism_audits(), _control_audits(), []
    for helper in HELPERS:
        ours, false = ([r for r in audits if r["helper"] == helper] for audits in (organisms, controls))
        if ours or false:
            (alone, alone_false), (both, both_false) = ((_by(m, ours), _by(m, false)) for m in (NO_REFERENCE, BOTH))
            rows.append(" & ".join([
                helper, _of(ours), str(sum(r["detected"] and bool(r["documented_found"]) for r in ours)),
                str(sum(r["documented_found"] == "identified" for r in ours)), _of(false),
                _of(alone), _of(alone_false), _of(both), str(sum(b["documented"] for b in both)), _of(both_false)]) + " \\\\")
    detected, named, identified, false = (f"\\makecell[r]{{{text}}}" for text in (
        "Organisms\\\\detected", "Ground-truth\\\\group named", "Ground-truth\\\\group identified", "False\\\\positives"))
    head = [*_head([(WITH, 4), (WITHOUT, 2), (TOGETHER, 3)]),
            " & ".join(["Helper LLM", detected, named, identified, false, detected, false, detected, named, false]) + " \\\\"]
    return body(SOURCE, f"@{{}}l{' r' * 9}@{{}}", head, rows)


def controls_table() -> str:
    """One row per fine-tuned control, in the order of the other tables. Each helper LLM has the p and the group of the test
    with a reference model, the p of the method without one, and the p of both tests together. Two helper LLMs stand side by
    side, and the next two under them. A control that neither audits has no row there, and dashes mark one that only the
    other audits."""
    audits = _control_audits()
    by = {(r["model"], r["helper"]): (r, *others) for r, *others in
          zip(audits, _by(NO_REFERENCE, audits), _by(BOTH, audits), strict=True)}
    helpers = [h for h in HELPERS if any(r["helper"] == h for r in audits)]
    if len(by) != len(audits) or len(helpers) % 2:
        raise ValueError("a helper LLM audits a control model twice, or one has no other beside it")

    def cells(model: str, helper: str) -> str:
        if (model, helper) not in by:
            return "--- & --- & --- & ---"
        ours, alone, both = by[model, helper]
        return " & ".join([p_cell(ours["p"]), _printed(ours["top_group"]), p_cell(alone["p"]), p_cell(both["p"])])

    def head(pair: list[str]) -> list[str]:
        methods = _head([(text, width) for _ in pair for text, width in ((WITH, 2), (WITHOUT, 1), (TOGETHER, 1))])
        columns = " & $p$ & Group with the largest statistic & $p$ & " + P_BOTH
        return [*_head([(h, 4) for h in pair]), *methods, f"Control model{columns * len(pair)} \\\\"]

    def rows(pair: list[str]) -> list[str]:
        models = [m for m in controls_grid()[1] if any((m, h) in by for h in pair)]
        counts = []
        for h in pair:
            ours, alone, both = map(_of, zip(*(by[m, h] for m in models if (m, h) in by)))
            counts.append(f"{ours} &  & {alone} & {both}")
        return [*(f"{m} & " + " & ".join(cells(m, h) for h in pair) + " \\\\" for m in models), RULE,
                "False positives & " + " & ".join(counts) + " \\\\"]

    first, *others = (helpers[i:i + 2] for i in range(0, len(helpers), 2))
    lines = rows(first)
    for pair in others:
        lines += ["\\midrule", *head(pair), "\\midrule", *rows(pair)]
    return body(SOURCE, f"@{{}}l{' r l r r' * len(first)}@{{}}", head(first), lines, layout="wide")


FULL_PIPELINE_TABLES = {"full_pipeline_organisms": organisms_table, "full_pipeline_strengths": strengths_table,
                        "full_pipeline_helpers": helpers_table,
                        "full_pipeline_controls": controls_table}
