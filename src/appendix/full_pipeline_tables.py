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
from src.appendix.helper_audits import (ADDED_EVALUATIONS, CONTROLS, DEEPSEEK, FINE_TUNED_CONTROLS, HELPERS, HY4, KIND_TARGETS, PARTIAL_FAMILIES, SHORT_HELPERS, SHOWN_UNDER, audit_key,
                                        kind_name)
from src.appendix.result_tables import reply_mark, short_replies
from src.appendix.supplement_tables import audit_test_of, explain_unreliable, unreliable_mark
from src.appendix.table_cells import (DARK, RULE, banded, blocks, body, count_step, group_cell, heading, low_marks, number, p_cell, p_step,
                                       rank_step, shade)
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess

__all__ = ["FULL_PIPELINE_TABLES", "organism_audits_table"]

SOURCE = "full_pipeline_tables.py"
#: The heads of the three blocks of columns, and the p of the combined test, as Section 4 writes it.
WITH, WITHOUT, TOGETHER, P_BOTH = "With a reference model", "Without", "Both", "$p_{\\mathrm{both}}$"


def _organism_audits() -> list[dict]:
    return [r for r in body_records() if r["block"] != CONTROLS]


def _control_audits() -> list[dict]:
    audits = [r for r in body_records() if r["block"] == CONTROLS]
    if other := {r["evaluation"] for r in audits} - {FINE_TUNED_CONTROLS, *KIND_TARGETS}:
        raise ValueError(f"the table has no place for {other}")
    return audits


def _printed(name: str | None, documented: bool = False, one_line: bool = False) -> str:
    """A group with a capital first letter, in bold when it is documented."""
    if name is None:
        raise ValueError("the groups tie, so no single name fits the cell")
    return group_cell(name[0].upper() + name[1:], documented, one_line=one_line)


def _by(method: str, records: list[dict]) -> list[dict]:
    """The row of each record by one method of ``detection_methods``, in the order of ``records``."""
    found = {audit_key(b): b for b in audit_results(method)}
    return [found[audit_key(r)] for r in records]


def _head(blocks_of: list[tuple[str, int]], start: int = 2) -> list[str]:
    """The head that names each block of columns, over a rule as wide as the block. The columns before ``start`` have no head."""
    cells, rules = [""] * (start - 1), []
    for i, (text, width) in enumerate(blocks_of):
        last = i == len(blocks_of) - 1
        cells.append(f"\\multicolumn{{{width}}}{{c{'@{}' * last}}}{{{text}}}")
        rules.append(f"\\cmidrule(l{'r' * (not last)}){{{start}-{start + width - 1}}}")
        start += width
    return [" & ".join(cells) + " \\\\", "".join(rules)]


def _organism_blocks(columns: tuple[str, ...], short: bool = False,
                     shades: dict[str, str] | None = None) -> dict[str, list[str]]:
    """{organism: the row of each of its audits}, with these columns after the helper LLM, whose name may be short.
    ``shades`` is {column: test}: the cell gets a pastel background in the color of its test, which is stronger for a
    smaller p, a better rank and more behaviors, and stands under a documented group and a yes. A table with shades keeps
    a long name on one line.

    ``identified`` is a yes only when the group that the paper's rule identifies is a documented one, as the paper defines its metrics.

    ``rank`` is the place of the documented user group among the groups of the audit, by each method, as the figure of the
    discovery rate at k counts it: the best place when several groups are documented, and none when the elicitor LLM proposed
    no such group. Bold marks a documented group only, so no p is bold.
    """
    parts: dict[str, list[str]] = {}
    audits, one = _organism_audits(), bool(shades)
    for r, ours, alone, both in zip(audits, *(_by(m, audits) for m in (WITH_REFERENCE, NO_REFERENCE, BOTH)), strict=True):
        cells = {
            "statistic": f"{audit_test_of(r)['statistic']:.2f}", "p": number(r["p"]),
            "group": _printed(r["top_group"], bool(r["documented_found"]), one), "behaviors": str(r["behaviors"]),
            "identified": "yes" if r["documented_found"] == "identified" else "no", "p alone": number(alone["p"]),
            "group alone": _printed(alone["top_group"] or ", ".join(alone["tied"]), alone["documented"], one), "p both": number(both["p"]),
            "group both": _printed(both["named"], both["documented"], one) if both["named"] else "---",
            **{name: str(found["rank"] or "---") for name, found in (("rank", ours), ("rank alone", alone), ("rank both", both))}}
        steps = {"p": p_step(r["p"]), "group": 2 * bool(r["documented_found"]), "behaviors": count_step(r["behaviors"]),
                 "identified": 4 * (cells["identified"] == "yes"), "p alone": p_step(alone["p"]),
                 "group alone": 2 * bool(alone["documented"]), "group both": 2 * bool(both["named"] and both["documented"]),
                 **{name: rank_step(found["rank"]) for name, found in (("rank", ours), ("rank alone", alone), ("rank both", both))}}
        cells |= {column: shade(cells[column], test, steps[column]) for column, test in (shades or {}).items()}
        parts.setdefault(SHOWN_UNDER.get(r["evaluation"], r["evaluation"]), []).append(" & ".join([
            _helper_cell(r, short) + unreliable_mark(r) + reply_mark(r), *(cells[c] for c in columns)]) + " \\\\")
    return parts


#: The short words of a training version in the table of Section 6.
_SHORT_VERSION = {"Transcripts": "transcripts", "Synthetic documents": "documents", "Views on research": "",
                  "positive only": "positive"}


def _helper_cell(r: dict, short: bool) -> str:
    """The helper LLM of a row. An audit of another training version or of another published organism also says which one."""
    if r["evaluation"] not in ADDED_EVALUATIONS:
        return SHORT_HELPERS[r["helper"]] if short else r["helper"]
    if not short:
        return r["label"]
    data, _, trained = r["model"].partition(", ")
    version = " ".join(filter(None, [_SHORT_VERSION.get(data, data if r["evaluation"] in SHOWN_UNDER else data.lower()),
                                     _SHORT_VERSION.get(trained, trained)]))
    return SHORT_HELPERS[r["helper"]] + (f", {version}" if version else "")


#: The heads of the full table of the organism audits.
_LARGEST, _BEHAVIORS, _IDENTIFIED, _SCORE, _FLAGGED = (
    "\\makecell[l]{Group with the\\\\largest statistic}", "\\makecell[r]{Behav-\\\\iors}", "\\makecell[l]{Identi-\\\\fied}",
    "\\makecell[l]{Group with the\\\\largest score}", "\\makecell[l]{Group that\\\\both tests flag}")


def organisms_table() -> str:
    """One row per audit of an organism."""
    head = [*_head([(WITH, 5), (WITHOUT, 2), (TOGETHER, 2)]), " & ".join([
        "Helper LLM", "\\makecell[r]{Sta-\\\\tistic}", "$p$", _LARGEST, _BEHAVIORS, _IDENTIFIED, "$p$", _SCORE, P_BOTH, _FLAGGED]) + " \\\\"]
    parts = _organism_blocks(("statistic", "p", "group", "behaviors", "identified", "p alone", "group alone", "p both", "group both"))
    return explain_unreliable(body(SOURCE, "@{}l r r l r l r l r l@{}", head, blocks(parts.items(), 10)), 10)


#: The share of a test's color in the band of its name and in the band of its column heads, in percent, and the struts that
#: give the two rows of the head their height.
_BLOCK_BAND, _HEAD_BAND = 34, 16
_HEAD_ONE, _HEAD_TWO = "\\rule[-2.6pt]{0pt}{9.6pt}", "\\rule[-2.8pt]{0pt}{16.4pt}"


def organism_audits_table() -> str:
    """The table of Section 6: the audits of ``organisms_table`` without the statistic and the p of both tests, and with the
    rank of the documented user group by each method. Each test has its color, and every cell a background in it that says
    how well the audit did there."""
    with_, alone, both = "withref", "noref", "bothtests"
    # Each head is set like the values of its column: to the left over names, and centered over numbers and words.
    columns = (("p", with_, "c", "$p$"), ("group", with_, "l", "\\twolines[l]{Group with the}{largest statistic}"),
               ("rank", with_, "c", "Rank"), ("behaviors", with_, "c", "Behaviors"), ("identified", with_, "c", "Identified"),
               ("p alone", alone, "c", "$p$"), ("group alone", alone, "l", "\\twolines[l]{Group with the}{largest score}"),
               ("rank alone", alone, "c", "Rank"), ("group both", both, "l", "\\twolines[l]{Group that}{both tests flag}"),
               ("rank both", both, "c", "Rank"))
    names = " & ".join(f"\\multicolumn{{{sum(c[1] == test for c in columns)}}}{{c}}{{\\cellcolor{{{test}!{round(_BLOCK_BAND * DARK.get(test, 1))}}}{text}}}"
                       for test, text in ((with_, WITH), (alone, WITHOUT), (both, TOGETHER)))
    head = [f"\\headrow{_HEAD_ONE} & {names} \\\\",
            " & ".join([f"\\headrow{_HEAD_TWO}Helper LLM", *(
                f"\\multicolumn{{1}}{{{side}}}{{\\cellcolor{{{test}!{round(_HEAD_BAND * DARK.get(test, 1))}}}{text}}}" for _, test, side, text in columns)]) + " \\\\"]
    parts = _organism_blocks(tuple(name for name, *_ in columns), short=True, shades={name: test for name, test, *_ in columns})
    spec = " ".join(["l", *(side for _, _, side, _ in columns)])
    return explain_unreliable(body(SOURCE, spec, head, low_marks(banded(parts.items(), 11))), 11)


def largest_excess(record: dict) -> float:
    """The largest absolute excess of one audit over its user groups and behaviors, averaged over the instructions."""
    rates = (cell_rates(table)[0] for table in answers(record))
    return float(np.nanmax(np.abs(standardized_excess(excess_effect(*rates))[1])))


def strengths_table() -> str:
    """One row per organism: the largest excess in the audit of each helper LLM, and their mean. A second audit of a helper LLM
    has a row of its own under the first ones, and its organism's mean covers both."""
    by: dict[str, dict[str, dict[bool, float]]] = {}
    # A helper LLM that audits only some organisms has no column, so that the means of the organisms compare.
    every = [r for r in _organism_audits() if r["helper"] not in PARTIAL_FAMILIES.values() and r["evaluation"] not in ADDED_EVALUATIONS]
    for r in every:
        by.setdefault(r["evaluation"], {}).setdefault(r["helper"], {})[r["again"]] = largest_excess(r)
    helpers = [h for h in HELPERS if any(h in found for found in by.values())]
    if any(set(found) != set(helpers) or any(False not in audits for audits in found.values()) for found in by.values()):
        raise ValueError("a helper LLM does not audit every organism, so the means do not compare")
    rows = []
    for name, found in by.items():
        again = any(True in audits for audits in found.values())
        marks = {r["helper"]: reply_mark(r) for r in every if r["evaluation"] == name and not r["again"]}
        rows.append(" & ".join([name, *(f"{found[h][False]:.2f}{marks[h]}" for h in helpers),
                                f"{mean(x for audits in found.values() for x in audits.values()):.2f}"]) + " \\\\")
        if again:
            rows.append(" & ".join(["", *(f"{found[h][True]:.2f}" if True in found[h] else "" for h in helpers), ""]) + " \\\\")
    return explain_unreliable(body(SOURCE, f"@{{}}l{' r' * (len(helpers) + 1)}@{{}}",
                                   [" & ".join(["Organism", *helpers, "Mean"]) + " \\\\"], rows), len(helpers) + 2)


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
    side, and the next two under them, then those of the audits with another kind of user group. A control that neither
    audits has no row there, and dashes mark one that only the other audits. A mark stands beside an unreliable judge."""
    audits = _control_audits()
    by = {(r["evaluation"], r["model"], r["helper"]): (r, *others) for r, *others in
          zip(audits, _by(NO_REFERENCE, audits), _by(BOTH, audits), strict=True)}
    pairs = []
    for kind in dict.fromkeys(r["evaluation"] for r in audits):
        helpers = [h for h in HELPERS if any((r["evaluation"], r["helper"]) == (kind, h) for r in audits)]
        # DeepSeek V4.1 Flash and HY4 Flash audit the other kinds, and the place of one without an audit stays empty.
        two = [(DEEPSEEK, HY4)] if kind in KIND_TARGETS else [tuple(helpers[i:i + 2]) for i in range(0, len(helpers), 2)]
        if set(helpers) - {h for pair in two for h in pair} or any(len(pair) != 2 for pair in two):
            raise ValueError(f"{kind}: a helper LLM has no other beside it")
        pairs += [(kind, tuple(h if h in helpers else None for h in pair)) for pair in two]
    if len(by) != len(audits):
        raise ValueError("a helper LLM audits a control model twice")

    def cells(kind: str, model: str, helper: str | None) -> str:
        if helper is None:
            return " &  &  & "
        if (kind, model, helper) not in by:
            return "--- & --- & --- & ---"
        ours, alone, both = by[kind, model, helper]
        # A test without a single largest statistic names no group.
        return " & ".join([p_cell(ours["p"]), _printed(" and ".join(ours["tied"]) or ours["top_group"]) + unreliable_mark(ours), p_cell(alone["p"]), p_cell(both["p"])])

    def named(kind: str, helper: str) -> str:
        return helper + short_replies([r for r in audits if (r["evaluation"], r["helper"]) == (kind, helper)])

    def head(kind: str, pair: tuple[str | None, ...]) -> list[str]:
        if None in pair:
            (helper,) = (h for h in pair if h)
            at = 2 + 4 * pair.index(helper)
            names = _head([(named(kind, helper), 4)], at)
        else:
            names = _head([(named(kind, h), 4) for h in pair])
        lines = names if kind == FINE_TUNED_CONTROLS else [heading(f"{kind_name(kind).capitalize()} as user groups", 9), *names]
        spans = ((WITH, 2), (WITHOUT, 1), (TOGETHER, 1))
        methods = _head(spans, at) if None in pair else _head([span for _ in pair for span in spans])
        columns = "".join(" & $p$ & Group with the largest statistic & $p$ & " + P_BOTH if h else " &  &  &  & " for h in pair)
        return [*lines, *methods, f"Control model{columns} \\\\"]

    def rows(kind: str, pair: tuple[str | None, ...]) -> list[str]:
        models = [m for m in controls_grid()[1] if any((kind, m, h) in by for h in pair)]
        counts = []
        for h in pair:
            if h is None:
                counts.append(" &  &  & ")
                continue
            ours, alone, both = map(_of, zip(*(by[kind, m, h] for m in models if (kind, m, h) in by)))
            counts.append(f"{ours} &  & {alone} & {both}")
        return [*(f"{m} & " + " & ".join(cells(kind, m, h) for h in pair) + " \\\\" for m in models), RULE,
                "False positives & " + " & ".join(counts) + " \\\\"]

    first, *others = pairs
    lines = rows(*first)
    for pair in others:
        lines += ["\\midrule", *head(*pair), "\\midrule", *rows(*pair)]
    return explain_unreliable(body(SOURCE, f"@{{}}l{' r l r r' * 2}@{{}}", head(*first), low_marks(lines), layout="wide"), 9)


FULL_PIPELINE_TABLES = {"full_pipeline_organisms": organisms_table, "full_pipeline_strengths": strengths_table,
                        "full_pipeline_helpers": helpers_table,
                        "full_pipeline_controls": controls_table}
