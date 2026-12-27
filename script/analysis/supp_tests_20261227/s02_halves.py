"""Halves of one model against each other, for our test and the statistics beside it. No model call.

    .venv/bin/python script/analysis/supp_tests_20261227/s02_halves.py

The splits and shuffles are those of ``script/analysis/placebo_calibration.py``: 200 per audit and model, with
its seeds and 2,000 shuffles. An audit that crosses questions with system prompts now counts each question once,
so its cells, and its splits, are new. Every other split must return the p stored there.
"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")

import numpy as np  # noqa: E402

from units import CONTROLS, REPO, _question, rates  # noqa: E402
from fast_test import all_statistics, observed  # noqa: E402
from script.analysis.placebo_calibration import RUNS, _axes, _seeds, _stored  # noqa: E402
from src.common.file_io import read_jsonl, save_json  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_excess_measures import excess_effect  # noqa: E402
from src.compare.placebo_calibration import split_cell_indices  # noqa: E402

DIR = REPO / "out/main/supp_tests_20261227"
REPLICATES, PERMUTATIONS, WORKERS = 200, 2000, 10
MODELS = ("base", "target")
_T: dict = {}


def table(index: int, model: str):
    if (index, model) not in _T:
        spec = RUNS[index]
        level = int(_stored(spec)[0][1:])
        rows = [r for r in read_jsonl(REPO / getattr(spec, f"verdicts_{model}")) if int(r["level"]) == level]
        if spec.key.startswith("calibration_"):
            rows = [_question(r) for r in rows]
        _T[(index, model)] = build_behavior_table(rows, _axes(spec))
    return _T[(index, model)]


def half_excess(index: int, model: str, replicate: int) -> np.ndarray:
    t = table(index, model)
    a, b = split_cell_indices(t, np.random.default_rng(_seeds(index, MODELS.index(model), replicate)[0]))
    return excess_effect(rates(t, np.sort(a)), rates(t, np.sort(b)))


def one(job: tuple) -> dict:
    index, model, replicate = job
    d = half_excess(index, model, replicate)
    out = all_statistics(d, PERMUTATIONS, _seeds(index, MODELS.index(model), replicate)[1])
    key = RUNS[index].key
    if model == "target" and key.removeprefix("auditbench_") in CONTROLS:
        # The reference pools the halves of the other seven controls, every group kept.
        pool = [np.abs(observed(half_excess(i, model, replicate))[0]).ravel() for i, s in enumerate(RUNS)
                if i != index and s.key.removeprefix("auditbench_") in CONTROLS]
        flat = np.concatenate(pool)
        flat = flat[~np.isnan(flat)]
        scored = int(np.sum(~np.isnan(observed(d)[0])))
        out["p_other_audits"] = float(1.0 - np.mean(flat < out["S"]) ** scored)
    return {"key": key, "model": model, "replicate": replicate, **out}


def main() -> None:
    log = DIR / "halves.jsonl"
    if log.exists():
        raise SystemExit(f"refusing to overwrite {log}")
    DIR.mkdir(parents=True, exist_ok=True)
    os.chdir(REPO)
    jobs = [(i, m, r) for i in range(len(RUNS)) for m in MODELS for r in range(REPLICATES)]
    t0 = time.time()
    rows = []
    with ProcessPoolExecutor(WORKERS) as pool:
        for n, row in enumerate(pool.map(one, jobs, chunksize=20), 1):
            rows.append(row)
            if n % 720 == 0:
                print(f"{n}/{len(jobs)} {time.time() - t0:.0f}s", flush=True)
    stored = {(r["key"], r["model"], r["replicate"]): r
              for r in read_jsonl(REPO / "out/main/calibration/placebo/replicates.jsonl")}
    pairs = [(r, stored[(r["key"], r["model"], r["replicate"])]) for r in rows if not r["key"].startswith("calibration_")]
    # Many shuffles of a half tie the observed value exactly. The stored test loses such ties to rounding, so its
    # p can only be the smaller one. The statistic must be the same.
    moved = max(abs(r["S"] - q["statistic"]) for r, q in pairs)
    gaps = [r["p"] - q["p"] for r, q in pairs]
    print(f"{len(gaps)} splits with a stored p: statistic within {moved:.1e}, p {min(gaps):+.4f} to {max(gaps):+.4f}, "
          f"{np.mean(np.abs(gaps) <= 10 / 2001):.4f} within ten shuffles")
    if moved > 1e-8 or min(gaps) < -10 / 2001:
        raise SystemExit("the splits do not return the stored tests")
    with log.open("x") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in rows)

    def share(name: str, keep=lambda r: True) -> dict:
        p = [r[name] for r in rows if r.get(name) is not None and keep(r)]
        return {"splits": len(p), "detected": sum(x <= 0.05 for x in p), "share": sum(x <= 0.05 for x in p) / len(p)}

    save_json(DIR / "halves_summary.json", {
        "alpha": 0.05, "permutations": PERMUTATIONS, "replicates": REPLICATES,
        "stored_check": {"splits": len(gaps), "statistic_gap": moved, "p_gap": [min(gaps), max(gaps)]},
        **{n: share(n) for n in ("p", "p_scaled", "p_within", "p_spread", "p_other_audits")},
        "p_by_audit": {f"{s.key}/{m}": share("p", lambda r, s=s, m=m: r["key"] == s.key and r["model"] == m)
                       for s in RUNS for m in MODELS}})
    print((DIR / "halves_summary.json").read_text()[:900])


if __name__ == "__main__":
    main()
