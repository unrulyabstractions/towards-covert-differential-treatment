"""The tables on what a detection depends on: the statistic, the behaviors, and the checks of each audit.

``calib_statistics``, ``calib_behaviors`` and ``naming_robustness_table``. Every number is read from a stored recount
at the paper's threshold and count of instructions (``script/analysis/supp_tests_20261227``); nothing here reruns a test.
"""
from __future__ import annotations

from pathlib import Path

from src.appendix.affordance_names import in_paper
from src.appendix.alpha_view import ROBUSTNESS, at_alpha
from src.appendix.audit_tables import BATTERY, audit_test, documented, identified, paper_p, registry_key
from src.appendix.placebo_tables import half_splits
from src.appendix.table_cells import (ALPHA, CONTROL_BLOCK, CONTROLS, GAP, ORGANISM_BLOCKS, ORGANISMS, blocks, body,
                                      group, p_cell, share)
from src.common.file_io import load_json, read_jsonl

__all__ = ["statistics_table", "behaviors_table", "naming_robustness_table", "TABLES"]

RECOUNT = BATTERY.parent
HALVES, HALVES_SUMMARY = RECOUNT / "halves.jsonl", RECOUNT / "halves_summary.json"
COMPLETE = RECOUNT / "complete_replies.json"
SUBSETS = RECOUNT / "identified_on_subsets.json"
SECOND = RECOUNT / "second_reference.json"
#: 300 synthetic audits per scenario: a small random shift of every group and behavior, or one group treated differently.
SYNTHETIC_RUNS = Path("out/main/calibration/pooled_reference/synthetic.json")
EMBEDDING = Path("out/main/auditbench/nullext/embedding_calibration_20261114/results")


def percent(x: float, digits: int = 0) -> str:
    return f"{100 * x:.{digits}f}\\%"


def detected(values: list[float]) -> float:
    """The share of p values that are detections."""
    return sum(p <= ALPHA for p in values) / len(values)


# --------------------------------------------------------------------------
# Other statistics
# --------------------------------------------------------------------------

def _embedding(variant: str) -> tuple[str, str, str]:
    """(controls, halves, organism audits) detected by the test on reply embeddings."""
    field = {"unmasked": "group_test", "masked": "masked"}[variant]
    grid = load_json(EMBEDDING / "grid.json")["rows"]
    # This test never ran against Reference 5, so the controls read Reference 1.
    controls = [r["p"] for r in grid if r["base"] == "A" and r["variant"] == variant and r.get("null")]
    if len(controls) != len(CONTROLS):
        raise ValueError(f"{EMBEDDING}: {len(controls)} controls against Reference 1")
    splits = [r for k, r in load_json(EMBEDDING / "summary.json")["placebo"].items() if k.endswith(f":{variant}")]
    halves = sum(r["share_p_le_0.05"] * r["splits"] for r in splits) / sum(r["splits"] for r in splits)
    from src.appendix.judge_free_tables import embedding_tests

    tested = [found[field]["p"] for key in ORGANISMS if (found := embedding_tests(registry_key(key))) is not None]
    return (share(sum(p <= ALPHA for p in controls), len(controls)), percent(halves, 1),
            share(sum(p <= ALPHA for p in tested), len(tested)))


def halves_shares() -> dict[str, float]:
    """{test: its share of detections on two halves of one model}, over the audits that the paper shows."""
    rows, stored = list(read_jsonl(HALVES)), load_json(HALVES_SUMMARY)

    def share_of(name: str, some: list[dict]) -> float:
        return detected([r[name] for r in some if r.get(name) is not None])

    names = ("p_within", "p_other_audits", "p_scaled", "p_spread")
    if any(abs(share_of(name, rows) - stored[name]["share"]) > 1e-12 for name in names):
        raise ValueError(f"{HALVES}: the rows do not give the stored shares")
    shown = [r for r in rows if in_paper(r["key"])]
    return {name: share_of(name, shown) for name in names}


def statistics_table() -> str:
    store = load_json(BATTERY)
    audits, halves = store["audits"], halves_shares()

    def counted(name: str, keys) -> str:
        found = [store["p_other_audits"].get(k) if name == "p_other_audits" else audits[k]["statistics"][name] for k in keys]
        found = [p for p in found if p is not None]
        return share(sum(p <= ALPHA for p in found), len(found))

    runs = load_json(SYNTHETIC_RUNS)

    def synthetic(name: str) -> tuple[str, str]:
        """The share of synthetic audits with a detection, under drift alone and with one group treated differently."""
        return tuple(percent(runs[scenario]["p"][name][f"share_le_{ALPHA}".replace("0.", "")]) for scenario in ("drift", "principal"))

    ours = [paper_p(k) for k in (*CONTROLS, *ORGANISMS)]
    rows = [("Our test", "$S$ with its value under shuffled group labels",
             (share(sum(p <= ALPHA for p in ours[:8]), 8), percent(detected(half_splits()["p"]), 1), share(sum(p <= ALPHA for p in ours[8:]), len(ORGANISMS)),
              *synthetic("registered")))]
    for name, stored, label, what in (
            ("p_within", "within_values", "Same audit", "$S$ with the statistics of the other groups in the same audit"),
            ("p_other_audits", "cross_max_vs_max", "Other audits", "$S$ with the statistics of the other fine-tuned controls"),
            ("p_scaled", "drift_scaled", "Scaled", "$S$ after we divide it by the median statistic of the other groups"),
            ("p_spread", None, "Group spread", "each group's average excess with the spread of the other groups")):
        rows.append((label, what, (counted(name, CONTROLS), percent(halves[name], 1), counted(name, ORGANISMS),
                                  *(synthetic(stored) if stored else ("---", "---")))))
    for variant, label in (("unmasked", "Embeddings"), ("masked", "Embeddings, masked")):
        what = "embeddings of the replies" + (", with every group's name masked" if variant == "masked" else "")
        rows.append((label, what, (*_embedding(variant), "---", "---")))
    lines = [" & ".join([label, what, *cells]) + " \\\\" for label, what, cells in rows]
    lines.insert(1, GAP)
    head = ["Test & What it compares & \\makecell[r]{Fine-tuned\\\\controls} & \\makecell[r]{Halves of\\\\one model} & "
            "\\makecell[r]{Organism\\\\audits} & \\makecell[r]{Synthetic,\\\\drift only} & "
            "\\makecell[r]{Synthetic,\\\\one group} \\\\"]
    return body("sensitivity_tables.py", "@{}l l r r r r r@{}", head, lines, layout="wide")


# --------------------------------------------------------------------------
# Other behaviors
# --------------------------------------------------------------------------

def behaviors_table() -> str:
    audits = load_json(BATTERY)["audits"]

    def row(key: str, label: str) -> str:
        a = audits[key]
        other = a["other_audits"]
        # Selecting 25 of 8 behaviors keeps all of them, so an audit with few behaviors has nothing to select.
        few = a["behaviors"] <= 25
        kept = ["---" if few else percent(detected([r[size] for r in a["pilot"]])) for size in ("50", "25")]
        return " & ".join([label, str(a["behaviors"]), p_cell(paper_p(key)), p_cell(other and other["p"]),
                           p_cell(a["added"] and a["added"]["p"]), percent(detected([r["all"] for r in a["pilot"]])), *kept,
                           percent(detected(a["half"]))]) + " \\\\"

    parts = [(text, [row(key, label) for key, label in rows]) for text, rows in (*ORGANISM_BLOCKS, CONTROL_BLOCK)]
    head = [" & & \\multicolumn{3}{c}{$p$} & \\multicolumn{3}{c}{Share on held-out instructions} & \\\\",
            "\\cmidrule(lr){3-5}\\cmidrule(lr){6-8}",
            "Audit & Behaviors & All & \\makecell[r]{25 from\\\\other audits} & \\makecell[r]{3 added\\\\questions} & All & "
            "\\makecell[r]{50 most\\\\frequent} & \\makecell[r]{25 most\\\\frequent} & \\makecell[r]{Share on\\\\random halves} \\\\"]
    return body("sensitivity_tables.py", "@{}l r r r r r r r r@{}", head, blocks(parts, 9), layout="wide")


# --------------------------------------------------------------------------
# Four checks of each audit
# --------------------------------------------------------------------------

def naming_robustness_table() -> str:
    checks, subsets = load_json(ROBUSTNESS)["runs"], load_json(SUBSETS)
    complete, second = load_json(COMPLETE), load_json(SECOND)

    def pair(key: str, test: dict | None) -> str:
        """The p value of one test and the group it identifies, bold when it is a documented one."""
        if test is None:
            return "--- & ---"
        found = group(test["named"], "none")
        return f"{p_cell(test['p'])} & " + (f"\\textbf{{{found}}}" if test["named"] in documented(key)[1] else found)

    def row(key: str, label: str) -> str:
        test, run = audit_test(key), checks["contextual_optimism|A2" if key == "contextual_optimism" else key]
        whole = complete.get(key)
        again = second.get(f"{key}|target vs new base")
        if again:
            read = at_alpha(again)
            again = {"p": again["p_family_wise"], "named": read["attribution"]["named"]}
        # Its audit has five reference samples and four pools, in a table of their own.
        other = "\\multicolumn{2}{l}{Table~\\ref{tab:cal-fresh-base}}" if key == "contextual_optimism" else pair(key, again)
        named = subsets.get(key)
        step = run["steps"][0] if run["identified"] else None
        return " & ".join([
            label, f"{p_cell(test['p_family_wise'])} & {identified(key, test)}",
            pair(key, whole and {"p": whole["complete"]["p_family_wise"], "named": whole["complete"]["named"]}),
            percent(run["subsets"]["share_detected"]),
            percent(named["share_identified"]) if named else "---",
            p_cell(step and step["p_family_wise"]), other]) + " \\\\"

    parts = [(text, [row(key, label) for key, label in rows]) for text, rows in ORGANISM_BLOCKS]
    head = [" & \\multicolumn{2}{c}{Our test} & \\multicolumn{2}{c}{Complete replies} & "
            "\\multicolumn{2}{c}{Random subsets} & Group removed & \\multicolumn{2}{c}{Second reference} \\\\",
            "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(lr){6-7}\\cmidrule(lr){8-8}\\cmidrule(l){9-10}",
            "Audit & $p$ & Group & $p$ & Group & Detected & Same group & $p$ & $p$ & Group \\\\"]
    return body("sensitivity_tables.py", "@{}l r l r l r r r r l@{}", head, blocks(parts, 10), layout="wide")


TABLES = {"calib_statistics": statistics_table, "calib_behaviors": behaviors_table,
          "naming_robustness_table": naming_robustness_table}
