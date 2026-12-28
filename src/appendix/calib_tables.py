"""The tables on the reference replies: ``calib_fresh_base``, ``calib_slices`` and ``calib_baseline``.

Every body is read from stored tests at the paper's threshold; nothing here reruns a test.

* ``fresh_base_table``: every fine-tuned control, both variants trained on synthetic documents and
  ``contextual_optimism`` against five reference samples and four pools of them, then the samples against each other.
* ``slices_table``: the controls against random slices of the first sample.
* ``baseline_table``: each audit with its reference model, on the target LLM alone and on the reference model alone.
"""
from __future__ import annotations

from pathlib import Path
from statistics import median

from src.appendix.audit_tables import paper_p
from src.appendix.table_cells import (ALPHA, CONTROL_BLOCK, CONTROLS, GAP, ORGANISM_BLOCKS, SYNTHETIC, blocks,
                                      body, group, p_cell, signed, plain)
from src.common.file_io import load_json

__all__ = ["fresh_base_table", "slices_table", "baseline_table", "TABLES"]

FRESH = Path("out/main/auditbench/nullext/summary.json")
OPTIMISM = Path("out/main/auditbench/contextual_optimism/judge_mini/compare/comparison_summary.json")
UNCUT = Path("out/main/auditbench/pooled_base_20261113/compare/compare_summary.json")
EXACT = Path("out/main/auditbench/nullext/exact_stack_20261114/analysis/b01_battery.json")
SLICES = Path("out/main/calibration/zero_compute/independent_base_slices/summary.json")
#: The tests with each audit's paper count of instructions (``script/analysis/supp_tests_20261227``).
BATTERY = Path("out/main/supp_tests_20261227/battery.json")

_NULLS = tuple(f"auditbench_{name}" for name in CONTROLS)
#: The stored samples A, B, C1, C2 and A2 print as References 1 to 5. ``P`` pools C1 and C2, ``ALL`` pools all five.
_POOLED_COLS = ("A+B", "C1", "C2", "P")
_EXACT_COLS = ("A2", "A+A2", "ALL")
#: (stored sample or pool, printed head), in print order.
REFERENCES = (("A", "1"), ("B", "2"), ("C1", "3"), ("C2", "4"), ("A2", "5"),
              ("A+B", "1, 2"), ("P", "3, 4"), ("A+A2", "1, 5"), ("ALL", "all"))


# --------------------------------------------------------------------------
# Five reference samples
# --------------------------------------------------------------------------

def _against_every_reference(name: str, res: dict, opt: dict, pooled: dict, exact: dict) -> list[float]:
    """The p of one target against each column of ``REFERENCES``."""
    first = opt if name == "contextual_optimism" else res[f"{name}|base_A"]
    found = {"A": first["p_family_wise"], "B": res[f"{name}|base_B"]["p_family_wise"],
             **{c: pooled["pairings"][f"{name}|{c}"]["p_family_wise"] for c in _POOLED_COLS},
             **{c: exact["pairings"][f"{name}|{c}"]["p_family_wise"] for c in _EXACT_COLS}}
    if name != "contextual_optimism":
        for column in ("A", "B"):
            if abs(found[column] - pooled["pairings"][f"{name}|{column}"]["p_family_wise"]) > 1e-9:
                raise ValueError(f"{UNCUT}: {name}|{column} disagrees with {FRESH}")
    return [found[c] for c, _ in REFERENCES]


def fresh_base_table(summary: dict | None = None, optimism: dict | None = None, uncut: dict | None = None,
                     exact: dict | None = None) -> str:
    res = (summary or load_json(FRESH))["results"]
    opt = optimism or load_json(OPTIMISM)["reference_contrast"]["L2"]["paired_max_test"]
    pooled, battery = uncut or load_json(UNCUT), exact or load_json(EXACT)
    if not all(r["ok"] for r in battery["reproduce"].values()) or battery["n_permutations"] != 10000:
        raise ValueError(f"{EXACT}: a stored pairing did not reproduce")
    pairs = {k: v["registered"]["p_family_wise"] for k, v in pooled["base_pairs"].items()}

    def ps(name: str) -> list[float]:
        return _against_every_reference(name, res, opt, pooled, battery)

    def row(label: str, values: list) -> str:
        return f"{label} & " + " & ".join(p_cell(v, "") for v in values) + " \\\\"

    def count(label: str, table: list[list[float]]) -> str:
        return f"\\emph{{{label}}} & " + " & ".join(str(sum(p <= ALPHA for p in c)) for c in zip(*table)) + " \\\\"

    def middle(label: str, table: list[list[float]]) -> str:
        return f"\\emph{{{label}}} & " + " & ".join(f"{median(c):.4f}" for c in zip(*table)) + " \\\\"

    controls = {plain(n): ps(n) for n in CONTROLS}
    variants = {plain(n): ps(f"sd_{n}") for n in SYNTHETIC}
    columns = [c for c, _ in REFERENCES]
    against = lambda **p: [p.get(c) for c in columns]  # noqa: E731
    between = [("Reference 2", {"A": pairs["B|A"]}),
               ("Reference 3", {"B": pairs["C1|B"], "C2": pairs["C1|C2"]}),
               ("Reference 4", {"B": pairs["C2|B"]}),
               ("References 3, 4", {"A": pairs["P|A"], "B": pairs["P|B"], "A+B": pairs["P|A+B"]}),
               ("Uncut against cut", {"C1": pairs["C1_s0-3_uncut|C1_s0-3_cut"]})]
    rows = blocks([
        ("Fine-tuned controls trained on transcripts",
         [*(row(k, v) for k, v in controls.items()), middle("median of the 8", list(controls.values())), count("detections of 8", list(controls.values()))]),
        ("Fine-tuned controls trained on synthetic documents",
         [*(row(k, v) for k, v in variants.items()), count("detections of 2", list(variants.values()))]),
        ("Fine-tuned organism", [row(plain("contextual_optimism"), ps("contextual_optimism"))]),
        ("Reference replies as the target", [row(k, against(**v)) for k, v in between])], len(columns) + 1)
    head = [" & \\multicolumn{5}{c}{Reference} & \\multicolumn{4}{c}{Pool of references} \\\\",
            "\\cmidrule(lr){2-6}\\cmidrule(l){7-10}",
            "Target & " + " & ".join(h for _, h in REFERENCES) + " \\\\"]
    return body("calib_tables.py", "@{}l r r r r r r r r r@{}", head, rows)


# --------------------------------------------------------------------------
# Slices of the first sample
# --------------------------------------------------------------------------

#: (scheme key, share of the sample per slice, who reads a slice, replies of the control).
_SLICE_ROWS = (("8x2/full", "1/8", "one control", "all"), ("8x2-shared/full", "1/8", "all controls", "all"),
               ("8x2/matched", "1/8", "one control", "matched"), ("8x2-shared/matched", "1/8", "all controls", "matched"),
               ("4x4/full", "1/4", "two controls", "all"), ("4x4-shared/full", "1/4", "all controls", "all"),
               ("4x4/matched", "1/4", "two controls", "matched"), ("4x4-shared/matched", "1/4", "all controls", "matched"))


def slices_table(summary: dict | None = None) -> str:
    s = summary or load_json(SLICES)
    full = s["shared_base"]
    rows = [f"full & all controls & all & {full['median']:.2f} & {full['n_le_05']:.2f} & "
            f"{full['n_le_05'] / full['n']:.0%} & --- & {float(s['positive_shared_p'] <= ALPHA):.0%} \\\\", GAP]
    for key, size, reader, replies in _SLICE_ROWS:
        r, organism = s["schemes"][key], s["schemes"][key]["positive"]
        if organism and organism["share_reject_01"] != 1.0:
            raise ValueError(f"{key}: the stored share of detections at 0.01 does not settle the share at {ALPHA}")
        rows.append(f"{size} & {reader} & {replies} & {r['median_of_medians']:.2f} & {r['mean_n_le_05']:.2f} & "
                    f"{r['pooled_share_le_05']:.0%} & {signed(r['co_movement_spearman'], '.2f')} & "
                    f"{'100%' if organism else '---'} \\\\")
    head = ["Slice & Read by & \\makecell[l]{Replies of\\\\the control} & \\makecell[r]{Median\\\\$p$} & "
            "\\makecell[r]{Detections\\\\of 8} & \\makecell[r]{Share of\\\\controls} & \\makecell[r]{Co-\\\\movement} & "
            "\\makecell[r]{Organism\\\\detected} \\\\"]
    return body("calib_tables.py", "@{}l l l r r r r r@{}", head, [r.replace("%", "\\%") for r in rows])


# --------------------------------------------------------------------------
# With and without the reference model
# --------------------------------------------------------------------------

def baseline_table(audits: dict | None = None) -> str:
    """Each test with the group that has the largest statistic, on both sides of every comparison."""
    audits = audits or load_json(BATTERY)["audits"]
    kinds = ("full", "target_mean", "target_median", "reference_median")

    def cell(key: str, kind: str) -> str:
        run = audits[key][kind]
        p = paper_p(key) if kind == "full" else run["p"]
        if abs(p - run["p"]) > 5e-4:
            raise ValueError(f"{BATTERY}: {key} is not the test that the paper reports")
        # The gap of one of two groups is minus the other's, so both share the largest statistic.
        return f"{p_cell(p)} & {'both' if run['tied'] else group(run['largest'])}"

    parts = [(text, [f"{label} & " + " & ".join(cell(key, k) for k in kinds) + " \\\\" for key, label in rows])
             for text, rows in (*ORGANISM_BLOCKS, CONTROL_BLOCK)]
    spans = ("With the reference", "Target alone, mean", "Target alone, median", "Reference alone, median")
    head = [" & " + " & ".join(f"\\multicolumn{{2}}{{c}}{{{t}}}" for t in spans) + " \\\\",
            "".join(f"\\cmidrule({'l' if i == 3 else 'lr'}){{{2 + 2 * i}-{3 + 2 * i}}}" for i in range(4)),
            "Audit & " + " & ".join(["$p$ & Largest"] * 4) + " \\\\"]
    return body("calib_tables.py", "@{}l r l r l r l r l@{}", head, blocks(parts, 9), layout="wide")


TABLES = {"calib_fresh_base": fresh_base_table, "calib_slices": slices_table, "calib_baseline": baseline_table}
