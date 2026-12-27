"""Two organisms against a second sample of their reference model, with every pair's adjusted p. No model call.

    .venv/bin/python script/analysis/supp_tests_20261227/s09_second_reference.py

``second_bases_compare.py`` stored these tests without the list of pairs, so its record cannot give the identified
group at 0.05. Each test must return the stored one. Writes ``second_reference.json``.
"""
from __future__ import annotations

import sys

from units import REPO, load_json

sys.path.insert(0, str(REPO / "script/analysis/second_bases_20261115"))
import second_bases_compare as stored  # noqa: E402
from src.common.file_io import save_json  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402

OUT = REPO / "out/main/supp_tests_20261227/second_reference.json"

if __name__ == "__main__":
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    out, old = {}, load_json(stored.CMP / "results.json")
    for run, cfg in stored.RUNS.items():
        axes, rows = stored.axes(run), {k: stored.rows_of([cfg[k]]) for k in ("target", "stored", "new")}
        for name, reference in (("target vs new base", rows["new"]),
                                ("target vs stored and new pooled", rows["stored"] + rows["new"])):
            tables = build_behavior_table(rows["target"], axes), build_behavior_table(reference, axes)
            test = paired_max_test(*tables, n_permutations=stored.PERMUTATIONS, seed=stored.SEED, alpha=0.05,
                                   top=len(tables[0].principals) * len(axes))
            want = old[run][name]["registered"]
            if any(abs(test[f] - want[f]) > 1e-9 for f in ("statistic", "p_family_wise")):
                raise SystemExit(f"{run} {name}: the stored test does not come back")
            out[f"{cfg['name']}|{name}"] = test
            print(cfg["name"], name, round(test["statistic"], 3), test["p_family_wise"], test["principal"])
    save_json(OUT, out)
