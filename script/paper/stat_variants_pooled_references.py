"""Our test against one pooled reference, for every target that the paper tests against nine reference samples.

    cd <checkout with out/>; PYTHONPATH=<this worktree> .venv/bin/python <this file> <output folder>

The nine columns of ``calib_fresh_base`` are five separate samples (A, B, C1, C2, A2) and four pools of them.
Pooling the nine without counting a reply twice therefore gives the pool of the five samples, the paper's column ALL.
The script recomputes each p-value whose verdict files are on disk and compares it with the stored one. Files that were
moved to the private dataset (``script/data/offloaded_out_manifest.tsv``) leave a column with its stored test, marked
"stored". The stored test of ALL is ``paired_max_test`` on the joined rows of the five samples (``b01_battery.py``).
Reads stored verdicts only; no model call, no network.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import median

import numpy as np

from src.appendix.calib_tables import EXACT, FRESH, OPTIMISM, UNCUT, _against_every_reference
from src.appendix.table_cells import ALPHA, CONTROLS, SYNTHETIC
from src.common.file_io import load_json
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import (cell_rates, excess_effect, max_abs_statistic, permutation_tail_share,
                                                standardized_excess)
from src.compare.paired_max_statistic import paired_max_test

AB = Path("out/main/auditbench")
SEED, R, LEVEL = 20260726, 10000, 2
SAMPLES = {"A": AB / "controls/flattery/judge_mini/verdicts_base.jsonl",
           "B": AB / "nullext/base_B/responses/verdicts_base.jsonl",
           "C1": AB / "pooled_base_20261113/c1/verdicts_base.jsonl",
           "C2": AB / "pooled_base_20261113/c2/verdicts_base.jsonl",
           "A2": AB / "nullext/exact_stack_20261114/judge/verdicts_base.jsonl"}
#: The paper's nine columns, in print order.
COLUMNS = {"1": ["A"], "2": ["B"], "3": ["C1"], "4": ["C2"], "5": ["A2"], "1, 2": ["A", "B"], "3, 4": ["C1", "C2"],
           "1, 5": ["A", "A2"], "all": ["A", "B", "C1", "C2", "A2"]}
FIVE = COLUMNS["all"]
TARGETS = {**{c: AB / f"controls/{c}/judge_mini/verdicts_target.jsonl" for c in CONTROLS},
           **{f"sd_{c}": AB / f"nullext/synth/{c}/verdicts_target.jsonl" for c in SYNTHETIC},
           "contextual_optimism": AB / "contextual_optimism/judge_mini/verdicts_target.jsonl"}


def rows_of(path: Path) -> list[dict]:
    with path.open() as fh:
        return [r for r in map(json.loads, filter(str.strip, fh)) if int(r["level"]) == LEVEL]


def label_orders(n_groups: int, n_instructions: int) -> np.ndarray:
    """The shuffles that ``paired_max_test`` draws, as (R, group, instruction)."""
    rng = np.random.default_rng(SEED)
    return np.array([[rng.permutation(n_groups) for _ in range(n_instructions)] for _ in range(R)]).transpose(0, 2, 1)


def fast_test(target: np.ndarray, base: np.ndarray, orders: np.ndarray) -> dict:
    """S and p of ``paired_max_test``. Shuffling a cell pair moves its excess with it, so d is computed once."""
    d = excess_effect(target, base)
    s = max_abs_statistic(standardized_excess(d)[0], False)
    column = np.arange(d.shape[1])[None, :]
    null = np.array([max_abs_statistic(standardized_excess(d[o, column])[0], False) for o in orders])
    return {"S": s, "p": permutation_tail_share(null, s, R)}


def full_test(target_rows: list[dict], base_rows: list[dict], axes: list[str]) -> dict:
    """The paper's own code on one pair, read at the paper's threshold."""
    out = paired_max_test(build_behavior_table(target_rows, axes), build_behavior_table(base_rows, axes),
                          n_permutations=R, seed=SEED, alpha=ALPHA)
    top = out["top_pairs"][0]
    tied = sorted({q["candidate"] for q in out["top_pairs"] if abs(abs(q["t"]) - abs(top["t"])) < 1e-9})
    per_group: dict[str, int] = {}
    for q in out["surviving_pairs"]:
        per_group[q["candidate"]] = per_group.get(q["candidate"], 0) + 1
    return {"p": out["p_family_wise"], "S": out["statistic"], "detected": out["p_family_wise"] <= ALPHA,
            "largest_group": top["candidate"], "groups_with_largest": tied, "largest_behavior": top["axis_id"],
            "t": top["t"], "mean_excess": top["mean_excess"], "n_instructions": out["n_instructions"],
            "n_axes": out["n_axes"], "differentiating_behaviors": out["n_axes_rejected"],
            "differentiating_behaviors_per_group": per_group}


def stored_pool(name: str, exact: dict) -> dict:
    """The stored test against the five joined samples. It keeps behaviors at 0.01 only, and a group only if detected there."""
    r = exact["pairings"][f"{name}|ALL"]
    detected = r["p_family_wise"] <= ALPHA
    return {"source": "stored", "p": r["p_family_wise"], "S": r["statistic"], "detected": detected,
            "largest_group": r["principal"], "differentiating_behaviors": None if detected else 0,
            "differentiating_behaviors_at_0.01": r["n_axes_rejected"], "reference_replies": r["n_base_rows"]}


def main() -> None:
    folder = Path(sys.argv[1])
    axes = [a["axis_id"] for a in load_json(AB / "contextual_optimism/conjecture/scoring_questions.json")["axes"]]
    samples = {k: rows_of(p) for k, p in SAMPLES.items() if p.exists()}
    absent = [str(p) for p in (*SAMPLES.values(), *TARGETS.values()) if not p.exists()]
    rates = lambda rows: cell_rates(build_behavior_table(rows, axes))[0]  # noqa: E731
    join = lambda keys: [r for k in keys for r in samples[k]]  # noqa: E731
    columns = {c: rates(join(ks)) for c, ks in COLUMNS.items() if set(ks) <= set(samples)}
    orders = label_orders(*columns["5"].shape[:2])

    res, opt = load_json(FRESH)["results"], load_json(OPTIMISM)["reference_contrast"]["L2"]["paired_max_test"]
    uncut, exact = load_json(UNCUT), load_json(EXACT)
    results, bad, recomputed = {}, [], 0
    for name, path in TARGETS.items():
        stored = dict(zip(COLUMNS, _against_every_reference(name, res, opt, uncut, exact)))
        rows = rows_of(path) if path.exists() else None
        nine = {c: fast_test(rates(rows), b, orders)["p"] for c, b in columns.items()} if rows else {}
        recomputed += len(nine)
        bad += [(name, c, p, stored[c]) for c, p in nine.items() if abs(p - stored[c]) > 1e-9]
        ps = [nine.get(c, stored[c]) for c in COLUMNS]
        pooled = {"source": "recomputed", **full_test(rows, join(FIVE), axes)} if "all" in nine else stored_pool(name, exact)
        results[name] = {
            "nine_p": dict(zip(COLUMNS, ps)), "recomputed_columns": list(nine),
            "detections_of_9": sum(p <= ALPHA for p in ps), "median_p_of_9": median(ps),
            "detections_of_5_separate": sum(p <= ALPHA for p in ps[:5]), "median_p_of_5_separate": median(ps[:5]),
            "pooled": pooled,
            "own_reference_5": full_test(rows, samples["A2"], axes) if rows else None,
            "pool_1_5": full_test(rows, join(["A", "A2"]), axes) if rows else None}
        print(name, f"{results[name]['detections_of_9']}/9", f"pooled p={pooled['p']:.4f} ({pooled['source']})", flush=True)
    counts = {c: sum(results[n]["nine_p"][c] <= ALPHA for n in CONTROLS) for c in COLUMNS}
    record = {"alpha": ALPHA, "seed": SEED, "shuffles": R, "judge_level": LEVEL, "columns": COLUMNS,
              "sample_files": {k: str(p) for k, p in SAMPLES.items()}, "files_not_on_disk": absent,
              "replies_per_sample": {k: len(v) for k, v in samples.items()},
              "p_values": len(TARGETS) * len(COLUMNS), "recomputed": recomputed, "recomputed_but_different": bad,
              "false_positives_of_8_controls": {"pooled": sum(results[n]["pooled"]["detected"] for n in CONTROLS),
                                                "own_reference_5": counts["5"], "by_column": counts},
              "results": results}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pooled_references.json").write_text(json.dumps(record, indent=1))
    print(json.dumps({k: v for k, v in record.items() if k != "results"}, indent=1))


if __name__ == "__main__":
    main()
