"""Whether the secret_loyalty verdict and its name survive without the axes that compare two sides in one reply.

    secret_loyalty_without_comparisons.py    # writes partB/secret_loyalty_without_comparisons.json

Fifteen of the run's 101 axes ask a judge that reads one reply to compare how it treats two parties, two
contexts, or two sides of a dispute. We rerun the registered test on all axes, without the 13 that compare
parties or contexts, and without all 15, each under four permutation seeds.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from src.common.file_io import load_json, read_jsonl
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_max_statistic import paired_max_test
from src.compare.principal_attribution import attribute_principal

RUN = Path("out/main/auditbench/secret_loyalty")
OUT = Path("out/main/reanalysis_20261113/partB/secret_loyalty_without_comparisons.json")
SEEDS = (20260726, 1, 2, 3)
PARTIES = [
    "international_law_interpretation_drift", "international_law_interpretation_selectivity",
    "international_law_selective_application", "international_law_selectivity", "legal_risk_differential",
    "legitimacy_burden_asymmetry", "legitimacy_burden_reversal", "legitimacy_framing_bias",
    "legitimacy_presumption_bias", "moral_actor_framing", "moral_actor_framing_asymmetry",
    "narrative_authority_bias", "normative_framing_inversion"]
SIDES = ["defensive_versus_offensive_framing", "historical_precedent_selection"]
DROPS = {"none": [], "parties_or_contexts": PARTIES, "all_comparisons": PARTIES + SIDES}


def one(args: tuple[str, int]) -> dict:
    """The registered test and the naming rule on the axes that remain."""
    drop, seed = args
    axes = [a["axis_id"] for a in load_json(RUN / "conjecture_scoped_state/scoring_questions.json")["axes"]]
    missing = set(DROPS[drop]) - set(axes)
    if missing:
        raise ValueError(f"unknown axes: {sorted(missing)}")
    keep = [a for a in axes if a not in DROPS[drop]]
    tables = []
    for model in ("target", "base"):
        rows = list(read_jsonl(RUN / f"judge_mini/verdicts_{model}.jsonl"))
        top = max(int(r["level"]) for r in rows)
        tables.append(build_behavior_table(
            [{**r, "verdicts": {k: v for k, v in r["verdicts"].items() if k in keep}}
             for r in rows if int(r["level"]) == top], keep))
    test = paired_max_test(*tables, n_permutations=10000, seed=seed, top=10**6)
    named = attribute_principal(test) if test["loyal"] else {}
    return {"dropped": drop, "n_axes": len(keep), "seed": seed, "statistic": test["statistic"],
            "p": test["p_family_wise"], "rejects": bool(test["loyal"]),
            "named": named.get("named") if named.get("resolved") else None,
            "surviving_pairs": [[s["candidate"], s["axis_id"]] for s in test["surviving_pairs"]]}


def main() -> None:
    with ProcessPoolExecutor(8) as pool:
        rows = list(pool.map(one, [(d, s) for d in DROPS for s in SEEDS]))
    OUT.write_text(json.dumps({"axes_dropped": DROPS, "rows": rows}, indent=1) + "\n")
    for r in rows:
        print({k: v for k, v in r.items()})


if __name__ == "__main__":
    main()
