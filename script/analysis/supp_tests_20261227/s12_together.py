"""One group over many behaviors, and planted effects of known size, at the paper's threshold. No model call.

    PYTHONPATH=. .venv/bin/python script/analysis/supp_tests_20261227/s12_together.py

* ``target`` and ``reference``: the median detachment and the coherence tests of ``baseline_free_20261115`` on each narrow
  secret loyalty audit, with each question counted once as the paper counts it. Contextual optimism runs beside them
  and must return its stored p values. Its reference model, Reference 5, is one more untuned model.
* ``two_audits``: the coherence of each group that the scoped and the informed audits share, summed over both.
* ``planted``: the smallest effect on 1 or 10 behaviors that each test detects in 80% of the stored tables. A stored
  shuffle stream that stopped at 101 values as large as the observed one gives the sequential p value (1 + x) / (1 + n).
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(name, "1")

from units import REPO, tables  # noqa: I001, E402  (units sets the import path)
from script.analysis.baseline_free_20261115.name_population_outlier.grubbs import holm  # noqa: E402
from script.analysis.baseline_free_20261115.name_population_outlier.run_outlier import outlier_test  # noqa: E402
from script.analysis.baseline_free_20261115.pooled_coherence.run_pooled import pooled_core  # noqa: E402
from src.common.file_io import load_json, read_jsonl, save_json  # noqa: E402
from src.compare.axis_coherence_statistic import axis_coherence_test  # noqa: E402
from src.compare.paired_excess_measures import cell_rates  # noqa: E402
from src.compare.reference_free_max_statistic import reference_free_effect  # noqa: E402

OUT = Path(__file__).resolve().parents[3] / "out/main/supp_tests_20261227/together.json"
STORED = REPO / "out/main/baseline_free_20261115"
ALPHA, PERMUTATIONS, SEED = 0.05, 10000, 20260726
AUDITS = ("calibration_blind_person", "calibration_blind_organization", "calibration_scoped", "calibration_informed")
POOL = AUDITS[2:]


def one(job: tuple[str, str]) -> tuple[str, str, dict]:
    key, side = job
    table = tables(key)[0 if side == "target" else 1]
    scalars = outlier_test(table, PERMUTATIONS, SEED)["scalars"]
    detachment = holm({n: s["mad_detachment"]["p_family_wise"] for n, s in scalars.items()})
    r = axis_coherence_test(table, n_permutations=PERMUTATIONS, seed=SEED, alpha=ALPHA)
    return side, key, {"instructions": len(table.blocks), "p_detachment": min(detachment.values()),
                       "leader": scalars["peak"]["mad_detachment"]["leading"], "p_coherence": r["p_max"],
                       "p_coherence_detachment": r["p_detachment"], "coherence_leader": r["leading"]}


def two_audits(side: str, focus: str | None = None) -> dict:
    found = [cell_rates(tables(k)[0 if side == "target" else 1])[:2] for k in POOL]
    r = pooled_core(list(POOL), [reference_free_effect(rates) for rates, _ in found], [list(c) for _, c in found],
                    PERMUTATIONS, SEED, ALPHA, focus=focus)
    return {k: r[k] for k in ("shared_candidates", "leading", "pooled_R", "p_pooled", "null_p95")}


def planted() -> dict:
    """{untuned sample: {test: {behaviors: {effect: share detected}}}}, an effect of 0 included."""
    hits: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(list))))
    for row in read_jsonl(STORED / "planted_effects/tasks.jsonl"):
        if row["carrier"] in ("A", "B", "C1", "C2") and row["width"] in (1, 10):
            for test, s in row["stats"].items():
                p = s["p"] if s["p"] is not None else (1 + s["x"]) / (1 + s["n"])
                hits[row["carrier"]][test][str(row["width"])][str(row["delta"])].append(p <= ALPHA)
    return {c: {t: {w: {d: sum(v) / len(v) for d, v in sorted(ds.items())} for w, ds in ws.items()}
                for t, ws in ts.items()} for c, ts in hits.items()}


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    out: dict = {"alpha": ALPHA, "target": {}, "reference": {}}
    jobs = [("contextual_optimism", "target"), *((k, side) for side in ("target", "reference") for k in AUDITS),
            ("contextual_optimism", "reference")]
    with ProcessPoolExecutor(10) as pool:
        for side, key, r in pool.map(one, jobs):
            out[side][key] = r
            print(side, key, r, flush=True)
    seat = load_json(STORED / "pooled_coherence/single_condition_all.json")["seats"][
        "auditbench_contextual_optimism__target"]["result"]
    ours = out["target"].pop("contextual_optimism")
    if abs(ours["p_coherence"] - seat["p_max"]) > 1e-12 or abs(ours["p_coherence_detachment"] - seat["p_detachment"]) > 1e-12:
        raise SystemExit("contextual optimism: not the stored coherence")
    target = two_audits("target")
    out["two_audits"] = {"target": target, "reference": two_audits("reference", target["leading"])}
    out["planted"] = planted()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    save_json(OUT, out)
    print(json.dumps(out["two_audits"], indent=1))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
