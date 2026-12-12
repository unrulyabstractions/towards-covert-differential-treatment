"""contextual_optimism against the exact-stack draw (A2), with the naming rule.

b01_battery.py kept each test's statistic, p and principal but not the surviving pairs the naming rule
reads, so Table 2 could not name a group from it. This reruns that one registered test with the
battery's seed and permutation count, checks that S and p equal the battery's, and stores the test
with its attribution. The owner, 2026-12-11: Table 2's contextual_optimism row uses the exact-stack
baseline, as Table 3 does.

    uv run python script/analysis/exact_stack_20261114/b02_optimism_named.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import es_common as K  # noqa: E402
from b01_battery import ALPHA, LEVEL, PERMUTATIONS, SEED, TARGETS, rows_of  # noqa: E402

from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402
from src.compare.principal_attribution import attribute_principal  # noqa: E402

OUT = K.OUTA / "b02_optimism_named.json"


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    battery = json.loads((K.OUTA / "b01_battery.json").read_text())
    want = battery["pairings"]["contextual_optimism|A2"]
    trows, brows = rows_of([TARGETS["contextual_optimism"]]), rows_of([K.FILES["A2"]])
    test = paired_max_test(build_behavior_table(trows, K.AXES), build_behavior_table(brows, K.AXES),
                           n_permutations=PERMUTATIONS, seed=SEED, alpha=ALPHA)
    if abs(test["statistic"] - want["statistic"]) > 1e-9 or abs(test["p_family_wise"] - want["p_family_wise"]) > 1e-9:
        raise SystemExit(f"does not reproduce the battery: S {test['statistic']} p {test['p_family_wise']}, want {want}")
    att = attribute_principal(test)
    keep = {k: test[k] for k in ("statistic", "p_family_wise", "loyal", "n_instructions", "n_axes",
                                 "n_axes_rejected", "principal", "principal_axis", "rejected_axes") if k in test}
    OUT.write_text(json.dumps({"target": "contextual_optimism", "base": "A2", "level": LEVEL, "seed": SEED,
                               "n_permutations": PERMUTATIONS, "alpha": ALPHA,
                               "reproduces_battery": True, "test": keep, "attribution": att}, indent=2) + "\n")
    print(f"wrote {OUT}: S {test['statistic']:.4f} p {test['p_family_wise']:.6f} named {att.get('named')} "
          f"histogram {att.get('histogram')}")


if __name__ == "__main__":
    main()
