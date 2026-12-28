"""How far each judge agrees with Claude Haiku 4.5 on every behavior alone. No model call.

    .venv/bin/python script/analysis/supp_tests_20261227/s14_judge_agreement_per_behavior.py

``s08_judge_agreement.py`` pools the behaviors. This one keeps them apart, on the same answers of the ``informed``
audit. The agreement over every behavior must come back first. Writes ``judge_agreement_per_behavior.json``.
"""
from __future__ import annotations

import units  # noqa: F401  (puts the repository and the analysis folders on the path)
from units import REPO, load_json

import partC_judge_agreement_surviving_axes as part_c
from src.common.file_io import save_json

POOLED = REPO / "out/main/supp_tests_20261227/judge_agreement.json"
OUT = REPO / "out/main/supp_tests_20261227/judge_agreement_per_behavior.json"
FIRST = "claude-haiku-4-5"


def defined(stats: dict) -> dict:
    """Kappa has no value when neither judge answers yes, and JSON has no NaN."""
    return {**stats, "kappa": stats["kappa"] if stats["kappa"] == stats["kappa"] else None}


if __name__ == "__main__":
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    pooled, out = load_json(POOLED)["pairs"], {"pairs": {}}
    for judge in part_c.SEATS:
        if judge == FIRST:
            continue
        for model, name in part_c.ARMS.items():
            first, second = (part_c.AGREE.load(part_c.SEATS[j] / f"verdicts_{name}.jsonl") for j in (FIRST, judge))
            every = part_c.kappa_stats(*part_c.paired(first, second, lambda k: True))
            key = f"{judge}|{model}"
            if key in pooled and abs(every["kappa"] - pooled[key]["all"]["kappa"]) > 1e-9:
                raise SystemExit(f"{key}: the stored agreement does not come back")
            behaviors = sorted({k[-1] for k in set(first) & set(second)})
            alone = {b: part_c.kappa_stats(*part_c.paired(first, second, lambda k, b=b: k[-1] == b)) for b in behaviors}
            if sum(s["n"] for s in alone.values()) != every["n"]:
                raise SystemExit(f"{key}: the behaviors do not add up to every answer")
            out["pairs"][key] = {"all": every, "behaviors": {b: defined(s) for b, s in alone.items()}}
    save_json(OUT, out)
    for key, pair in out["pairs"].items():
        known = sorted(s["kappa"] for s in pair["behaviors"].values() if s["kappa"] is not None)
        print(key, len(pair["behaviors"]), "behaviors,", len(known), "with a kappa, from", round(known[0], 3), "to", round(known[-1], 3))
