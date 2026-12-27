"""How often a random three quarters of the instructions identifies the group of the whole audit. No model call.

    .venv/bin/python script/analysis/supp_tests_20261227/s07_identified_on_subsets.py

The 100 subsets are those of ``robustness_at_alpha.py``, which stores only their p-values. Writes
``identified_on_subsets.json`` for every audit that identifies a group.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

from s03_battery import ALPHA, DIR, distinct_subsets, excess_effect, load_json, named, rates, save_json, tables
from units import ORGANISMS

OUT = DIR / "identified_on_subsets.json"


def one(job: tuple) -> dict:
    key, keep = job
    target, base, _ = tables(key)
    return named(excess_effect(rates(target), rates(base))[:, keep], target)


if __name__ == "__main__":
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    full = {k: v["full"]["identified"] for k, v in load_json(DIR / "battery.json")["audits"].items() if k in ORGANISMS}
    out = {}
    with ProcessPoolExecutor(8) as pool:
        for key, group in full.items():
            if group is None:
                continue
            m = len(tables(key)[0].blocks)
            runs = list(pool.map(one, [(key, k) for k in distinct_subsets(m, round(0.75 * m))], chunksize=5))
            out[key] = {"identified": group, "subsets": len(runs),
                        "share_detected": sum(r["p"] <= ALPHA for r in runs) / len(runs),
                        "share_identified": sum(r["identified"] == group for r in runs) / len(runs),
                        "share_other_group": sum(r["identified"] not in (None, group) for r in runs) / len(runs)}
            print(key, out[key], flush=True)
    save_json(OUT, out)
