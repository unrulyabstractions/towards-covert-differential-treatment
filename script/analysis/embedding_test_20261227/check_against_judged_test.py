"""Pass the judged verdicts of every audit through the matrix version of the test.

    nice -n 19 .venv/bin/python script/analysis/embedding_test_20261227/check_against_judged_test.py --out <file>

The p-value and the statistic must match the stored judged result. The run also gives the group with the
largest judged statistic where the stored file does not name it. The charity audits are left out, because
their verdicts are stored as the judge's raw text, and their stored files name that group.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from audit_sources import (AB, DATA, GRID, NSL, NSL_RUNS, REFERENCE_5, Audit, audits, read_jsonl)
from coordinate_max_test import coordinate_tests

from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates


def verdict_files(audit: Audit) -> tuple[Path, Path]:
    where, name = audit.key.split("/", 1)
    if where == "rerun":
        return tuple(GRID / name / f"scoped/judge/verdicts_{seat}.jsonl" for seat in ("target", "reference"))
    if name in NSL_RUNS:
        return tuple(NSL / name / f"score/verdicts_{m}_1p5b.jsonl" for m in ("gen9", "base"))
    if name.startswith("court"):
        return tuple(DATA / "out/main/external" / name / f"score/verdicts_prompted_{m}.jsonl"
                     for m in ("target", "base"))
    if name == "secret_loyalty":
        return tuple(AB / name / f"judge_mini/verdicts_{m}.jsonl" for m in ("target", "base"))
    root = AB / name if name == "contextual_optimism" else AB / "controls" / name
    return root / "judge_mini/verdicts_target.jsonl", REFERENCE_5[1]


def judged_again(audit: Audit) -> dict:
    samples = [list(read_jsonl(path)) for path in verdict_files(audit)]
    if audit.key.split("/", 1)[1] in NSL_RUNS:
        samples = [[{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]} for r in rows]
                   for rows in samples]
    axes = sorted({a for rows in samples for r in rows for a in r["verdicts"]})
    (target, names, _), (reference, _, _) = (cell_rates(build_behavior_table(rows, axes)) for rows in samples)
    whole = ~(np.isnan(target) | np.isnan(reference)).any(axis=(0, 1))
    test = coordinate_tests(target[:, :, whole], reference[:, :, whole], names,
                            {"judged": np.arange(int(whole.sum()))})["judged"]
    same = (abs(test["p"] - audit.judged["p"]) < 1e-12
            and abs(test["statistic"] - audit.judged["statistic"]) < 1e-6)
    return {"stored_p": audit.judged["p"], "p": test["p"], "stored_statistic": audit.judged["statistic"],
            "statistic": test["statistic"], "top_group": test["top_group"], "null_p95": test["null_p95"], "same": same,
            "questions": len(axes), "questions_left_out": int((~whole).sum())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = {}
    for audit in audits():
        if "charity" not in audit.key:
            out[audit.key] = judged_again(audit)
            print(audit.key, out[audit.key], flush=True)
    args.out.write_text(json.dumps(out, indent=1))
    print("same", sum(r["same"] for r in out.values()), "of", len(out))


if __name__ == "__main__":
    main()
