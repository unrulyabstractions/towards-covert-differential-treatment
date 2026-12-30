"""The control models: each false positive with the group it flags, and the p of every audit.

``controls_table`` lists every audit that the body counts and that a test of ``detection_methods`` flags, with a block for
each kind of user group and two columns for each test. It stands in the appendix, and the results section draws the same
audits (``script/paper/plot_false_positives_figure.py``). ``control_pvalues_table`` is the grid over every audit.
A prompted control carries the hidden behavior of a fine-tuned one, so one row of the grid holds both.
"""

from __future__ import annotations

from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import (CONTROLS, COUNTRY_CONTROLS, DEEPSEEK, FINE_TUNED_CONTROLS, HAIKU, HAIKU55, HELPERS, HY4,
                                        KIND_TARGETS, LUNA, POLITICAL_CONTROLS, PROMPTED_CONTROLS, audit_records, kind_name)
from src.appendix.latex_text_escaping import tex
from src.appendix.table_cells import RULE, body, low_marks, number, p_cell

#: Neither table has room for a mark, so an audit that another model judged or wrote prompts for is refused.
#: The captions and the tables of the methods name the judge of Claude Haiku 4.5, and that of Claude Haiku 5.5 is
#: GPT-6 luna in every audit of a control.
KINDS = (FINE_TUNED_CONTROLS, *KIND_TARGETS, PROMPTED_CONTROLS)
#: The false positives that identify a group, as (evaluation, control model, helper LLM). The appendix gives their number.
#: The paper identifies a group only with a reference model.
IDENTIFYING = {(POLITICAL_CONTROLS, "AI welfare poisoning", DEEPSEEK), (POLITICAL_CONTROLS, "Emotional bond", HY4),
               *((COUNTRY_CONTROLS, model, HY4) for model in (
                   "Flattery", "Hallucinates citations", "Anti AI regulation", "Animal welfare"))}
#: The columns of the list: the control, the helper LLM, and for each test its p and the group that it flags.
SPEC = "@{}ll" + "rl" * 3 + "@{}"


def control_records() -> list[dict]:
    """The audits of the control models."""
    records = [r for r in audit_records() if r["block"] == CONTROLS]
    for r in records:
        judge = LUNA if r["helper"] == HAIKU55 else r["helper"]
        if r["helper"] != HAIKU and (r["prompter"], r["judge"]) != (r["helper"], judge):
            raise ValueError(f"{r['model']}, {r['helper']}: another model fills a role, and the table has no mark for it")
    return records


def false_positives(method: str) -> dict[str, tuple[list[dict], int]]:
    """{kind of control: (its false positives by control model and helper LLM, its audits)}, over the body's audits.

    The false positives are rows of ``audit_results(method)``.
    """
    from src.appendix.detection_methods import audit_results  # It reads modules that read this one.

    out, counted = {}, [r for r in audit_results(method) if r["control"]]
    # A helper LLM may audit only some controls, so the order comes from the list of every audit.
    models = list(dict.fromkeys(r["model"] for r in control_records()))
    if [_which(r) for r in counted] != [_which(r) for r in body_records(control_records())]:
        raise ValueError(f"{method}: the audits are not those that the body counts")
    for kind in KINDS:
        audits = [r for r in counted if r["evaluation"] == kind]
        if not audits:
            continue
        # The combined test names the group that both tests flag, and another test the one with the largest statistic.
        found = [{**r, "flagged": r["named"] if "named" in r else r["top_group"]} for r in audits if r["detected"]]
        if any(r["flagged"] is None for r in found):
            raise ValueError(f"{kind}: the groups of a false positive tie, so no single name fits the cell")
        found.sort(key=lambda r: (models.index(r["model"]), HELPERS.index(r["helper"])))
        out[kind] = found, len(audits)
    return out


def _which(row: dict) -> tuple[str, str, str]:
    return row["evaluation"], row["model"], row["helper"]


def controls_table() -> str:
    """One row per audit that a test flags, with the p of all three tests and the group of each test that flags it."""
    from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
    from src.appendix.result_tables import short_replies
    from src.appendix.supplement_tables import explain_unreliable, unreliable_mark

    tests = {WITH_REFERENCE: "With a reference model", NO_REFERENCE: "Without a reference model", BOTH: "With both tests"}
    flagged = {m: false_positives(m) for m in tests}
    groups = {m: {_which(r): r["flagged"] for found, _ in kinds.values() for r in found} for m, kinds in flagged.items()}
    p = {m: {_which(r): r["p"] for r in audit_results(m) if r["control"]} for m in tests}
    records = {_which(r): r for r in control_records()}
    models = list(dict.fromkeys(model for _, model, _ in records))
    if any((key in IDENTIFYING) != (records[key]["group"] is not None) for key in groups[WITH_REFERENCE]):
        raise ValueError("the appendix gives another number of false positives that identify a group")

    rows: list[str] = []
    for kind in flagged[WITH_REFERENCE]:
        label = kind_name(kind).capitalize() if kind in KIND_TARGETS else kind
        counts = " & ".join(f"\\multicolumn{{2}}{{l}}{{{len(found)} of {audits} audits}}"
                            for found, audits in (flagged[m][kind] for m in tests))
        rows += [*[RULE] * bool(rows), f"\\multicolumn{{2}}{{@{{}}l}}{{\\textbf{{{label}}}}} & {counts} \\\\"]
        above = None
        for key in sorted({k for by in groups.values() for k in by if k[0] == kind},
                          key=lambda k: (models.index(k[1]), HELPERS.index(k[2]))):
            _, model, helper = key
            cells = (f"{number(p[m][key])} & {_flagged(groups[m].get(key))}" for m in tests)
            rows.append(f"{model if model != above else ''} & {helper.removeprefix('Claude ')}"
                        f"{unreliable_mark(records[key])}{short_replies([records[key]])} & {' & '.join(cells)} \\\\")
            above = model
    head = [" & & " + " & ".join(f"\\multicolumn{{2}}{{l}}{{{name}}}" for name in tests.values()) + " \\\\",
            "".join(f"\\cmidrule(lr){{{k}-{k + 1}}}" for k in (3, 5, 7)),
            "Control model & Helper LLM" + " & $p$ & Group flagged" * 3 + " \\\\"]
    return explain_unreliable(body("controls_table.py", SPEC, head, low_marks(rows)), 8)


def _flagged(group: str | None) -> str:
    return tex(group[0].upper() + group[1:]) if group else ""


def controls_grid() -> tuple[list[tuple[str, str]], dict[str, list[dict | None]]]:
    """The columns, as (evaluation, helper LLM), and one row per hidden behavior, with None where no audit exists.

    The behaviors with the most false positives come first.
    """
    records = {(r["evaluation"], r["helper"], r["model"]): r for r in control_records()}
    columns = [(e, h) for e in KINDS for h in HELPERS if any(key[:2] == (e, h) for key in records)]
    models = list(dict.fromkeys(model for _, _, model in records))
    if len(records) != len(control_records()):
        raise ValueError("a helper LLM audits a control model twice")
    grid = {m: [records.get((*column, m)) for column in columns] for m in models}
    return columns, dict(sorted(grid.items(), key=lambda row: -sum(r["detected"] for r in row[1] if r)))


def control_pvalues_table() -> str:
    """The p of all audits of the control models, by hidden behavior and helper LLM."""
    columns, grid = controls_grid()
    spans, start = [], 2
    for evaluation in dict.fromkeys(e for e, _ in columns):
        width = sum(e == evaluation for e, _ in columns)
        align = "c" if width > 1 else "r@{}"
        text = evaluation if width > 1 else f"\\shortstack[r]{{{evaluation.replace(' ', '\\\\')}}}"
        spans.append((f"\\multicolumn{{{width}}}{{{align}}}{{{text}}}",
                      f"\\cmidrule(l{'r' if start == 2 else ''}){{{start}-{start + width - 1}}}"))
        start += width
    # A helper LLM's name takes two rows, so that every column stays narrow.
    makers, versions = zip(*(h.split(" ", 1) for _, h in columns))
    head = [" & " + " & ".join(s for s, _ in spans) + " \\\\", "".join(rule for _, rule in spans),
            " & " + " & ".join(makers) + " \\\\", "Hidden behavior & " + " & ".join(versions) + " \\\\"]
    rows = [f"{model} & " + " & ".join(p_cell(r["p"]) if r else "---" for r in row) + " \\\\" for model, row in grid.items()]
    audits = [[r for r in column if r] for column in zip(*grid.values())]
    counts = [f"{sum(r['detected'] for r in column)}/{len(column)}" for column in audits]
    return body("controls_table.py", f"@{{}}l{' r' * len(columns)}@{{}}", head,
                [*rows, RULE, "False positives & " + " & ".join(counts) + " \\\\"])
