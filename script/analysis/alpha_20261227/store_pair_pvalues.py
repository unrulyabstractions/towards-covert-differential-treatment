"""Every pair's adjusted p-value for the six tests whose stored record kept only the pairs at 0.01. No model call.

    .venv/bin/python script/analysis/alpha_20261227/store_pair_pvalues.py

The paper reads a detection and its most differentiating behaviors at one threshold. Most stored tests list
every (group, behavior) pair with its adjusted p. Six do not: the four other judges and the swapped helpers
of the narrow secret loyalty, and contextual_optimism against the fresh reference sample. This reruns each
with its own tables, seed and permutation count, checks that the statistic, the p-value and the pairs at
0.01 equal the stored record, and stores every pair.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
for folder in (REPO, REPO / "script/analysis/planted_favorites_20261223", REPO / "script/analysis/exact_stack_20261114"):
    sys.path.insert(0, str(folder))

from src.common.file_io import load_json, save_json  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402

OUT = REPO / "out/main/alpha_20261227/pair_pvalues.json"
SEATS = ("seat_gemini", "seat_mini", "seat_nano", "seat_grok", "helper_swap")
OPTIMISM = "contextual_optimism|A2"
KEEP = ("statistic", "p_family_wise", "n_permutations", "n_instructions", "n_axes", "candidates")


def _pairs(test: dict, alpha: float) -> set[tuple[str, str]]:
    return {(p["candidate"], p["axis_id"]) for p in test["top_pairs"] if p["p_adjusted"] <= alpha}


def _record(test: dict) -> dict:
    pairs = [{k: p[k] for k in ("candidate", "axis_id", "t", "p_adjusted")} for p in test["top_pairs"]]
    return {**{k: test[k] for k in KEEP}, "top_pairs": pairs}


def seat(name: str) -> tuple[str, dict]:
    """One judge or helper set of the narrow secret loyalty, with the question as the unit."""
    import question_unit_checks as checks

    target, base = checks.tables(name)
    test = paired_max_test(target, base, n_permutations=10000, top=10**6)
    want = load_json(checks.OUT / "question_unit_checks.json")[name]
    stored = {(p["candidate"], p["axis_id"]) for p in want["surviving"]}
    if abs(test["statistic"] - want["S"]) > 1e-9 or test["p_family_wise"] != want["p"] or _pairs(test, 0.01) != stored:
        raise SystemExit(f"{name}: does not reproduce question_unit_checks.json")
    return name, _record(test)


def optimism(_: str) -> tuple[str, dict]:
    """contextual_optimism against the fresh reference sample (A2)."""
    import b01_battery as battery
    import es_common as common

    rows = [battery.rows_of([path]) for path in (battery.TARGETS["contextual_optimism"], common.FILES["A2"])]
    test = paired_max_test(*(build_behavior_table(r, common.AXES) for r in rows),
                           n_permutations=battery.PERMUTATIONS, seed=battery.SEED, top=10**6)
    want = load_json(common.OUTA / "b02_optimism_named.json")
    stored = want["attribution"]["histogram"]
    found: dict[str, int] = {}
    for group, _axis in _pairs(test, 0.01):
        found[group] = found.get(group, 0) + 1
    if (abs(test["statistic"] - want["test"]["statistic"]) > 1e-9
            or abs(test["p_family_wise"] - want["test"]["p_family_wise"]) > 1e-12 or found != stored):
        raise SystemExit("contextual_optimism|A2: does not reproduce b02_optimism_named.json")
    return OPTIMISM, _record(test)


def run(name: str) -> tuple[str, dict]:
    return optimism(name) if name == OPTIMISM else seat(name)


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    with ProcessPoolExecutor(6) as pool:
        out = dict(pool.map(run, (*SEATS, OPTIMISM)))
    save_json(OUT, out)
    for name, test in out.items():
        print(name, round(test["statistic"], 3), round(test["p_family_wise"], 4), len(test["top_pairs"]), "pairs",
              len(_pairs(test, 0.01)), "at 0.01,", len(_pairs(test, 0.05)), "at 0.05")


if __name__ == "__main__":
    main()
