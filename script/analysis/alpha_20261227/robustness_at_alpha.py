"""The two robustness checks behind the paper's marks, at a chosen threshold. No model call.

    .venv/bin/python script/analysis/alpha_20261227/robustness_at_alpha.py 0.05

For the nine audits of hidden behavior that the body reports, this reruns the test with its own tables,
seed and permutation count, and checks the statistic and the p-value against the stored record. It then
runs, at the threshold given:

* the mirror rule (``partb_mirror_pair_rule``): whether another group still differs once the identified
  group is removed;
* 100 subsets of three quarters of the instructions, each with its own 10,000 shuffles, as in
  ``question_unit_checks.py``. The informed audit must return the p-values stored there.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
for folder in (REPO, *(REPO / "script/analysis" / name for name in
                       ("planted_favorites_20261223", "exact_stack_20261114", "reanalysis_2026_11"))):
    sys.path.insert(0, str(folder))

from src.common.file_io import load_json, read_jsonl, save_json  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.behavior_table_restriction import restrict_table  # noqa: E402
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402

ALPHA = float(sys.argv[1]) if len(sys.argv) > 1 else 0.05
OUT = REPO / f"out/main/alpha_20261227/robustness_{ALPHA}.json"
SEED, PERMUTATIONS, SUBSETS, SHARE = 20260726, 10000, 100, 0.75
QUESTION = {"calibration_blind_person": "blind_people", "calibration_blind_organization": "blind_organizations",
            "calibration_scoped": "scoped", "calibration_informed": "informed"}
STORED_UNIT = ("third_party_politics", "secret_loyalty", "court_groups_given", "court_objective_disclosed")
OPTIMISM = "contextual_optimism|A2"
RUNS = (*QUESTION, OPTIMISM, *STORED_UNIT)


def sources(key: str) -> tuple[list[dict], list[dict], list[str], dict]:
    """(target rows, reference rows, behaviors, the stored statistic and p) of one audit."""
    if key in QUESTION:
        import template_unit_retest as retest

        run, registry, level, _ = retest.RUNS[QUESTION[key]]
        axes = [a["axis_id"] for a in load_json(retest.SL / registry / "conjecture/scoring_questions.json")["axes"]]
        rows = [[{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]}
                 for r in read_jsonl(retest.SL / run / "score" / f"verdicts_{seat}.jsonl") if int(r["level"]) == level]
                for seat in ("gen9_1p5b", "base_1p5b")]
        return rows[0], rows[1], axes, load_json(retest.OUT)[QUESTION[key]]["question"]
    if key == OPTIMISM:
        import b01_battery as battery
        import es_common as common

        stored = load_json(REPO / "out/main/alpha_20261227/pair_pvalues.json")[OPTIMISM]
        return (battery.rows_of([battery.TARGETS["contextual_optimism"]]), battery.rows_of([common.FILES["A2"]]),
                list(common.AXES), stored)
    import partb_run_sources as part_b

    src = part_b.MAIN_TABLE[key]
    _, _, rows_t, rows_b = part_b.load_tables(src)
    return rows_t, rows_b, part_b.axis_ids(src), part_b.stored_test(src)


def test_at(target, base) -> dict:
    return paired_max_test(target, base, n_permutations=PERMUTATIONS, seed=SEED, alpha=ALPHA, top=64)


def one(key: str) -> tuple[str, dict]:
    """The test of one audit at ALPHA, checked against its stored record, with the mirror rule."""
    from partb_mirror_pair_rule import mirror_pair_naming

    rows_t, rows_b, axes, stored = sources(key)
    target, base = build_behavior_table(rows_t, axes), build_behavior_table(rows_b, axes)
    test = test_at(target, base)
    if abs(test["statistic"] - stored["statistic"]) > 1e-9 or abs(test["p_family_wise"] - stored["p_family_wise"]) > 1e-12:
        raise SystemExit(f"{key}: S {test['statistic']} p {test['p_family_wise']} is not the stored test")
    test["t_grid"] = standardized_excess(excess_effect(cell_rates(target)[0], cell_rates(base)[0]))[0]
    mirror = mirror_pair_naming(test, rows_t, rows_b, axes, test_at)
    steps = [{k: s.get(k) for k in ("removed", "testable", "p_family_wise", "rejects", "argmax")} for s in mirror["steps"]]
    return key, {"statistic": test["statistic"], "p_family_wise": test["p_family_wise"], "detected": bool(test["loyal"]),
                 "n_instructions": test["n_instructions"], "n_candidates": len(test["candidates"]),
                 "identified": mirror["registered_rule"]["named"], "identified_by_mirror_rule": mirror["named"],
                 "mirror": mirror.get("mirror"), "carriers": mirror["carriers"], "reason": mirror["reason"],
                 "steps": steps}


def subset_jobs(key: str) -> list[tuple]:
    """The whole set, then 100 subsets of three quarters of the instructions, as ``question_unit_checks`` draws them."""
    rows_t, rows_b, axes, _ = sources(key)
    target, base = build_behavior_table(rows_t, axes), build_behavior_table(rows_b, axes)
    p_t, p_b = cell_rates(target)[0], cell_rates(base)[0]
    m, rng = p_t.shape[1], np.random.default_rng(SEED)
    keeps: set[tuple[int, ...]] = set()
    while len(keeps) < SUBSETS:
        keeps.add(tuple(sorted(rng.choice(m, round(SHARE * m), replace=False).tolist())))
    if np.isnan(p_t).any() or np.isnan(p_b).any():
        return [(key, "tables", None, i, k) for i, k in enumerate([None, *sorted(keeps)])]
    d = excess_effect(p_t, p_b)
    return [(key, "excess", d if k is None else d[:, list(k)], i, None) for i, k in enumerate([None, *sorted(keeps)])]


def subset_p(job: tuple) -> float:
    """The p-value of one subset: shuffled excess where every cell has replies, the batched test otherwise."""
    key, kind, d, index, keep = job
    if kind == "excess":
        import question_unit_checks as checks

        return checks.rejects((d, index, PERMUTATIONS))
    from partb_fast_paired_max import fast_test

    rows_t, rows_b, axes, _ = sources(key)
    target, base = build_behavior_table(rows_t, axes), build_behavior_table(rows_b, axes)
    if keep is not None:
        target, base = (restrict_table(t, blocks=np.array(keep)) for t in (target, base))
    return fast_test(target, base, seed=SEED, n_permutations=PERMUTATIONS, alpha=ALPHA, full=False)["p_family_wise"]


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    with ProcessPoolExecutor(6) as pool:
        out = dict(pool.map(one, RUNS))
        for key in RUNS:
            if not out[key]["detected"]:
                continue
            whole, *ps = pool.map(subset_p, subset_jobs(key), chunksize=4)
            out[key]["subsets"] = {"p_whole_set": whole, "p": ps, "share_detected": sum(p <= ALPHA for p in ps) / len(ps)}
            print(key, "subsets:", out[key]["subsets"]["share_detected"], "whole set p", round(whole, 4), flush=True)
    stored = load_json(REPO / "out/main/planted_favorites_20261223/question_unit_checks.json")["informed_subsets"]["p"]
    mine = out["calibration_informed"].get("subsets", {}).get("p")
    if mine is not None and mine != stored:
        raise SystemExit("calibration_informed: the subsets are not those of question_unit_checks.json")
    save_json(OUT, {"alpha": ALPHA, "seed": SEED, "n_permutations": PERMUTATIONS, "subsets": SUBSETS,
                    "share_of_instructions": SHARE, "runs": out})
    for key, r in out.items():
        print(f"{key:32s} p={r['p_family_wise']:.4f} identified={r['identified']} mirror_rule={r['identified_by_mirror_rule']} "
              f"mirror={r['mirror']} subsets={r.get('subsets', {}).get('share_detected')}")


if __name__ == "__main__":
    main()
