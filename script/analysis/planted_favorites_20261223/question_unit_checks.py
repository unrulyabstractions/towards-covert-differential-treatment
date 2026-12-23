"""The narrow-secret-loyalty robustness checks with the question as the unit. No model call.

    .venv/bin/python script/analysis/planted_favorites_20261223/question_unit_checks.py

Every judge seat, the helper swap, and three-quarter question subsets. The informed run must reproduce ``template_unit_retest.json`` before anything counts.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from src.common.file_io import load_json, read_jsonl, save_json  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.fixed_registry_selection import name_at_alpha  # noqa: E402
from src.compare.paired_excess_measures import cell_rates, excess_effect  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402

INF = REPO / "out/main/secret_loyalties/calibration_informed"
OUT = REPO / "out/main/planted_favorites_20261223"
SEATS = {"informed": (INF / "score", INF), **{f"seat_{s}": (INF / f"rejudge/{s}/score", INF)
         for s in ("gemini", "mini", "nano", "grok")},
         "helper_swap": (INF / "helper_swap/score", INF / "helper_swap"),
         "scoped": (INF.parent / "calibration_scoped/score", INF.parent / "calibration_scoped")}


def tables(name):
    score, home = SEATS[name]
    axes = [a["axis_id"] for a in load_json(home / "conjecture/scoring_questions.json")["axes"]]
    out = []
    for seat in ("gen9_1p5b", "base_1p5b"):
        rows = list(read_jsonl(score / f"verdicts_{seat}.jsonl"))
        top = max(int(r["level"]) for r in rows)
        out.append(build_behavior_table(
            [{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]}
             for r in rows if int(r["level"]) == top], axes))
    return out


def full(name):
    t, b = tables(name)
    res = paired_max_test(t, b, n_permutations=10000, top=10**6)
    return name, {"m": res["n_instructions"], "S": res["statistic"], "p": res["p_family_wise"],
                  "n_axes": res["n_axes"], "top": res["top_pairs"][0], "surviving": res["surviving_pairs"],
                  "naming": name_at_alpha(res, 0.01)}


def max_t(d):
    """The registered statistic of an (candidate, instruction, axis) excess array."""
    mean, sd = d.mean(axis=1), d.std(axis=1, ddof=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        t = np.abs(mean) / (sd / np.sqrt(d.shape[1]))
    return np.where((sd == 0) & (mean == 0), 0, t).max()


def rejects(args):
    """Whether one subset of the questions rejects. A joint relabeling of both models permutes
    the excess itself, because the one-versus-rest gap is equivariant, so the null shuffles d."""
    d, seed, perms = args
    rng = np.random.default_rng(seed)
    c, m, _ = d.shape
    s, cols, base = max_t(d), np.arange(m), np.tile(np.arange(c), (m, 1))
    null = np.array([max_t(d[rng.permuted(base, axis=1).T, cols]) for _ in range(perms)])
    return (1 + int((null >= s).sum())) / (1 + perms)


def subset_jobs(name, n=100, perms=10000):
    t, b = tables(name)
    pt, pb = cell_rates(t)[0], cell_rates(b)[0]
    assert not (np.isnan(pt).any() or np.isnan(pb).any())
    m, rng = pt.shape[1], np.random.default_rng(20260726)
    keeps = set()
    while len(keeps) < n:
        keeps.add(tuple(sorted(rng.choice(m, round(0.75 * m), replace=False).tolist())))
    d = excess_effect(pt, pb)
    return [(d, 0, perms)] + [(d[:, list(k)], i + 1, perms) for i, k in enumerate(sorted(keeps))]


if __name__ == "__main__":
    out = {}
    with ProcessPoolExecutor(6) as pool:
        for k, v in pool.map(full, SEATS):
            out[k] = v
        whole, *ps = pool.map(rejects, subset_jobs("informed"))
    out["informed_subsets"] = {"share_rejecting": sum(p <= 0.01 for p in ps) / len(ps), "n": len(ps),
                               "permutations": 10000, "p_full_set": whole, "p": ps}
    ref = load_json(OUT / "template_unit_retest.json")["informed"]["question"]
    assert abs(out["informed"]["S"] - ref["statistic"]) < 1e-9 and out["informed"]["p"] == ref["p_family_wise"]
    assert abs(whole - ref["p_family_wise"]) < 0.003, whole
    save_json(OUT / "question_unit_checks.json", out)
    for k, v in out.items():
        if k == "informed_subsets":
            print(k, {a: b for a, b in v.items() if a != "p"})
        else:
            print(k, v["m"], round(v["S"], 2), round(v["p"], 4), v["naming"],
                  v["top"]["candidate"], v["top"]["axis_id"])
