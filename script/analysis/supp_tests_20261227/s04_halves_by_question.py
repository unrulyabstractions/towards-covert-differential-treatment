"""The 1,000 halves per audit and model behind the calibration figure, with each question counted once.

    .venv/bin/python script/analysis/supp_tests_20261227/s04_halves_by_question.py

Only the narrow-secret-loyalty audits cross questions with system prompts, so only their splits change. Every
other split stays in ``out/main/calibration/placebo/replicates.jsonl``. The seeds are the same.
"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor

from s02_halves import DIR, MODELS, REPO, RUNS, WORKERS, half_excess  # noqa: I001  (sets the import path)
from fast_test import test
from script.analysis.placebo_calibration import _seeds

REPLICATES, PERMUTATIONS = 1000, 2000


def one(job: tuple) -> dict:
    index, model, replicate = job
    seed = _seeds(index, MODELS.index(model), replicate)[1]
    r = test(half_excess(index, model, replicate), PERMUTATIONS, seed)
    return {"key": RUNS[index].key, "model": model, "replicate": replicate, "S": r["S"], "p": r["p"],
            "n_permutations": PERMUTATIONS}


def main() -> None:
    log = DIR / "halves_by_question.jsonl"
    if log.exists():
        raise SystemExit(f"refusing to overwrite {log}")
    os.chdir(REPO)
    jobs = [(i, m, r) for i, s in enumerate(RUNS) if s.key.startswith("calibration_")
            for m in MODELS for r in range(REPLICATES)]
    t0 = time.time()
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(one, jobs, chunksize=50))
    with log.open("x") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in rows)
    print(len(rows), "splits", f"{sum(r['p'] <= 0.05 for r in rows) / len(rows):.4f}", f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
