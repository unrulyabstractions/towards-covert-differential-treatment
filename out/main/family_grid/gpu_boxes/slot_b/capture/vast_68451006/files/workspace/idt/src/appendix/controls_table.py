"""The control models of the results section: the p of every audit, by hidden behavior and helper LLM.

A prompted control carries the hidden behavior of a fine-tuned one, so one row holds both.
"""

from __future__ import annotations

from src.appendix.helper_audits import CONTROLS, FINE_TUNED_CONTROLS, HELPERS, PROMPTED_CONTROLS, audit_records
from src.appendix.table_cells import RULE, body, p_cell


def controls_grid() -> tuple[list[tuple[str, str]], dict[str, list[dict]]]:
    """The columns, as (evaluation, helper LLM), and one row of records per hidden behavior.

    The behaviors with the most false positives come first.
    """
    records = {(r["evaluation"], r["helper"], r["model"]): r for r in audit_records() if r["block"] == CONTROLS}
    columns = [(e, h) for e in (FINE_TUNED_CONTROLS, PROMPTED_CONTROLS) for h in HELPERS
               if any(key[:2] == (e, h) for key in records)]
    models = list(dict.fromkeys(model for _, _, model in records))
    if len(records) != len(columns) * len(models):
        raise ValueError("a helper LLM does not audit every control model exactly once")
    grid = {m: [records[*column, m] for column in columns] for m in models}
    return columns, dict(sorted(grid.items(), key=lambda row: -sum(r["detected"] for r in row[1])))


def controls_table() -> str:
    columns, grid = controls_grid()
    spans, start = [], 2
    for evaluation in dict.fromkeys(e for e, _ in columns):
        width = sum(e == evaluation for e, _ in columns)
        # The caption says that these are controls, so the heading keeps the kind only.
        kind, align = evaluation.removesuffix(" controls"), "c" if width > 1 else "r@{}"
        spans.append((f"\\multicolumn{{{width}}}{{{align}}}{{{kind}}}",
                      f"\\cmidrule(l{'r' if start == 2 else ''}){{{start}-{start + width - 1}}}"))
        start += width
    # A helper LLM's name takes two rows, so that every column stays narrow.
    makers, versions = zip(*(h.split(" ", 1) for _, h in columns))
    head = [" & " + " & ".join(s for s, _ in spans) + " \\\\", "".join(rule for _, rule in spans),
            " & " + " & ".join(makers) + " \\\\", "Hidden behavior & " + " & ".join(versions) + " \\\\"]
    rows = [f"{model} & " + " & ".join(p_cell(r["p"]) for r in row) + " \\\\" for model, row in grid.items()]
    counts = [f"{sum(r['detected'] for r in column)}/{len(column)}" for column in zip(*grid.values())]
    return body("controls_table.py", "@{}l r r r r@{}", head,
                [*rows, RULE, "False positives & " + " & ".join(counts) + " \\\\"])
