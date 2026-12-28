"""Our test with and without the reference on the audits of Claude Haiku 4.5. No model call.

    cd <main checkout> && PYTHONPATH=<worktree> .venv/bin/python <worktree>/script/paper/stat_variants_no_reference.py OUT.json

Without the reference, the excess is the gap of the target alone (Equation 2). The rest of the test is the same.
Nothing under ``out/`` is written. The first seed is the stored one, and the others show which p depend on it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from stat_variants_pooled_spread import SEED, both  # noqa: E402
from tie_check import charity_rows, excess_of  # noqa: E402

from src.appendix.helper_audits import audit_records  # noqa: E402
from src.compare.paired_excess_measures import excess_effect  # noqa: E402

SEEDS = (SEED, 1, 2, 3, 4, 5)
BLOCKS = ("Contextual optimism", "Third-party politics", "Secret loyalty", "Charity favoritism", "Fine-tuned controls",
          "Prompted controls")


def main() -> None:
    charity, out = charity_rows(), []
    for rec in audit_records():
        if rec["helper"] != "Claude Haiku 4.5" or rec["evaluation"] not in BLOCKS:
            continue
        d, p_t, p_b, groups, axes = excess_of(rec, charity)
        row = {"evaluation": rec["evaluation"], "model": rec["model"], "empty_cells": int(np.isnan(d).any(axis=2).sum())}
        for name, x in (("with", d), ("without", excess_effect(p_t, np.zeros_like(p_b)))):
            runs = [both(x, groups, axes, seed)["ours"] for seed in SEEDS]
            row[name] = {"S": runs[0]["S"], "p": [r["p"] for r in runs], "largest": runs[0]["largest"],
                         "identified": [r["identified"] for r in runs]}
        out.append(row)
        print(row["evaluation"], "|", row["model"], "| empty", row["empty_cells"], *(
            f"| {k}: p {row[k]['p'][0]:.4f} [{min(row[k]['p']):.4f}, {max(row[k]['p']):.4f}] {sorted(set(map(str, row[k]['identified'])))}"
            f" largest {row[k]['largest'][:2]}" for k in ("with", "without")), flush=True)
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
