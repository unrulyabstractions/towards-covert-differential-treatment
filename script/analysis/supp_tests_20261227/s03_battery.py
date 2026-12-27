"""Every variant of the test that the sensitivity appendix reports, at 0.05 and at the paper's count. No model call.

    .venv/bin/python script/analysis/supp_tests_20261227/s03_battery.py

Per audit: the full test and its group; the target alone against the mean and the median of the other groups, and
the reference alone; the three added questions; 25 behaviors taken from other audits; 25 or 50 behaviors chosen on
a random quarter of the instructions and tested on the rest, 20 times; 50 random halves of the behaviors; 20 seeds
of the shuffles; 100 subsets of the instructions and 100 subsets of the replies at each of three sizes; the
statistics tried beside ours. ``gate.json`` must hold.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ProcessPoolExecutor

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(name, "1")

import numpy as np  # noqa: E402

from units import CONTROLS, REPO, UNITS, rates, tables  # noqa: E402
from fast_test import SEED, all_statistics, observed, test  # noqa: E402
from src.common.file_io import load_json, save_json  # noqa: E402
from src.compare.axis_pruning_selection import pooled_axis_rates, select_top_axes, split_instructions  # noqa: E402
from src.compare.paired_excess_measures import excess_effect  # noqa: E402
from src.compare.principal_attribution import attribute_principal  # noqa: E402
from src.compare.reference_free_max_statistic import reference_free_effect  # noqa: E402
from src.conjecture.guaranteed_axis_registry import GUARANTEED_AXES  # noqa: E402

DIR = REPO / "out/main/supp_tests_20261227"
ALPHA, WORKERS = 0.05, 10
PRUNING_ROOT, HALVES_ROOT = 2026102847, 2026102848
SHARES = (0.25, 0.5, 0.75)
ADDED = [a[0] for a in GUARANTEED_AXES]


def stored_key(key: str) -> str:
    return key if key.startswith(("calibration_", "court_")) else f"auditbench_{key}"


def mean_excess(p: np.ndarray) -> np.ndarray:
    """Each group against the mean of the others, on one model alone."""
    return excess_effect(p, np.where(np.isnan(p), np.nan, 0.0))


def named(d: np.ndarray, target, **kwargs) -> dict:
    """The test with the group it identifies at ALPHA."""
    r = test(d, grids=True, **kwargs)
    detected = r["p"] <= ALPHA
    groups, axes = target.principals, target.axes
    pairs = [{"candidate": groups[c], "axis_id": axes[j]} for c, j in zip(*np.nonzero(r["adjusted"] <= ALPHA))]
    att = attribute_principal({"loyal": detected, "principal": groups[r["group"]], "n_axes": d.shape[2],
                               "surviving_pairs": pairs})
    row = np.nanmax(np.abs(r["t"]), axis=1)
    return {"S": r["S"], "p": r["p"], "largest": groups[r["group"]], "tied": int(np.sum(row >= r["S"] - 1e-9)) > 1,
            "identified": att["named"], "behaviors_detected": len({p["axis_id"] for p in pairs}),
            "behavior": axes[r["behavior"]] if d.shape[2] == len(axes) else None}


def distinct_subsets(m: int, size: int, n: int = 100) -> list[list[int]]:
    rng, keeps = np.random.default_rng(SEED), set()
    while len(keeps) < n:
        keeps.add(tuple(sorted(rng.choice(m, size, replace=False).tolist())))
    return [list(k) for k in sorted(keeps)]


def thinned(table, share: float, rng) -> np.ndarray:
    """A random share of every cell's replies, at least one per cell."""
    cell = table.group_of.astype(np.int64) * len(table.blocks) + table.block_of
    order = np.lexsort((rng.random(cell.size), cell))
    ranked = cell[order]
    start = np.r_[0, np.flatnonzero(np.diff(ranked)) + 1]
    size = np.diff(np.r_[start, ranked.size])
    place = np.arange(ranked.size) - np.repeat(start, size)
    keep = place < np.maximum(1, np.round(share * np.repeat(size, size)))
    return np.sort(order[keep])


def one(job: tuple) -> tuple:
    key, kind, args = job
    target, base, _ = tables(key)
    d = excess_effect(rates(target), rates(base))
    m, n_axes = d.shape[1], d.shape[2]
    index = {"calibration_blind_organization": 0, "calibration_scoped": 1, "calibration_informed": 2,
             "contextual_optimism": 3, "third_party_politics": 4, "secret_loyalty": 5, "court_groups_given": 6,
             "court_objective_disclosed": 7, **{c: 8 + i for i, c in enumerate(CONTROLS)},
             "calibration_blind_person": 16, "calibration_informed_helper_swap": 17}[key]
    if kind == "single":
        out = {"n_instructions": m, "groups": d.shape[0], "behaviors": n_axes, "full": named(d, target),
               "target_mean": named(mean_excess(rates(target)), target),
               "target_median": named(reference_free_effect(rates(target)), target),
               "reference_median": named(reference_free_effect(rates(base)), target),
               "statistics": all_statistics(d)}
        added = [target.axes.index(a) for a in ADDED if a in target.axes]
        out["added"] = named(d[:, :, added], target) if len(added) == 3 else None
        fire = load_json(REPO / "out/main/calibration/zero_compute/fixed_registry/selections.json"
                         )[stored_key(key)].get("fire")
        if fire:
            kept = [target.axes.index(a) for a in fire["axis_ids"]]
            out["other_audits"] = {"kept": len(kept), **named(d[:, :, kept], target)}
        else:
            out["other_audits"] = None
        return key, kind, args, out
    if kind == "pilot":
        rng = np.random.default_rng(np.random.SeedSequence([PRUNING_ROOT, index, args]))
        pilot, held = split_instructions(m, 0.25, rng)
        fired = pooled_axis_rates([target, base], pilot)
        out = {"all": test(d[:, held])["p"]}
        for k in (25, 50):
            kept = select_top_axes(fired, k)[0]
            out[str(k)] = test(d[:, held][:, :, kept])["p"]
            out[f"kept_{k}"] = int(kept.size)
        return key, kind, args, out
    if kind == "half":
        rng = np.random.default_rng(np.random.SeedSequence([HALVES_ROOT, index, args]))
        kept = np.sort(rng.choice(n_axes, size=int(round(0.5 * n_axes)), replace=False))
        return key, kind, args, test(d[:, :, kept])["p"]
    if kind == "seed":
        seed = int(np.random.SeedSequence([HALVES_ROOT, index, 10**6]).generate_state(20)[args])
        return key, kind, args, test(d, seed=seed)["p"]
    share, i, keep = args
    if kind == "instructions":
        return key, kind, (share, i), test(d[:, keep])["p"]
    rng = np.random.default_rng(np.random.SeedSequence([SEED, index, int(100 * share), i]))
    cut = excess_effect(rates(target, thinned(target, share, rng)), rates(base, thinned(base, share, rng)))
    return key, "replies", (share, i), test(cut)["p"]


def other_audits_reference() -> dict:
    """S against the largest of M values drawn from the other controls, every group kept."""
    grids = {}
    for key in (*CONTROLS, "contextual_optimism"):
        target, base, _ = tables(key)
        grids[key] = np.abs(observed(excess_effect(rates(target), rates(base)))[0])
    out = {}
    for key, t in grids.items():
        flat = np.concatenate([grids[c].ravel() for c in CONTROLS if c != key])
        flat = flat[~np.isnan(flat)]
        out[key] = float(1.0 - np.mean(flat < np.nanmax(t)) ** int(np.sum(~np.isnan(t))))
    return out


def main() -> None:
    path = DIR / "battery.json"
    if path.exists():
        raise SystemExit(f"refusing to overwrite {path}")
    if not all(v["match"] for v in load_json(DIR / "gate.json")["units"].values()):
        raise SystemExit("gate.json: a stored test was not reproduced")
    jobs = []
    for key in UNITS:
        m = len(tables(key)[0].blocks)
        jobs.append((key, "single", None))
        jobs += [(key, "pilot", i) for i in range(20)] + [(key, "half", i) for i in range(50)]
        jobs += [(key, "seed", i) for i in range(20)]
        for share in SHARES:
            jobs += [(key, "instructions", (share, i, k))
                     for i, k in enumerate(distinct_subsets(m, round(share * m)))]
            jobs += [(key, "replies", (share, i, None)) for i in range(100)]
    out: dict = {k: {"pilot": [], "half": [], "seed": [], "instructions": {str(s): [] for s in SHARES},
                     "replies": {str(s): [] for s in SHARES}} for k in UNITS}
    t0 = time.time()
    with ProcessPoolExecutor(WORKERS) as pool:
        for n, (key, kind, args, r) in enumerate(pool.map(one, jobs, chunksize=8), 1):
            if kind == "single":
                out[key].update(r)
            elif kind in ("instructions", "replies"):
                out[key][kind][str(args[0])].append(r)
            else:
                out[key][kind].append(r)
            if n % 1000 == 0:
                print(f"{n}/{len(jobs)} {time.time() - t0:.0f}s", flush=True)
    save_json(path, {"alpha": ALPHA, "seed": SEED, "permutations": 10000, "audits": out,
                     "p_other_audits": other_audits_reference()})
    print("wrote", path, f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
