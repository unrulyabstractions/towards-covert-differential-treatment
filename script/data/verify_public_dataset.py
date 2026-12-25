"""Recompute every run's registered test from the public parquet files alone and compare it with ``runs``.

    uv run --with pyarrow python script/data/verify_public_dataset.py <dataset dir>
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402
from src.compare.principal_attribution import attribute_principal  # noqa: E402


def check(job: tuple[str, dict]) -> tuple[str, bool, str]:
    root, want = job
    run = want["run"]
    axes = [a["axis_id"] for a in pq.read_table(f"{root}/axes.parquet").to_pylist() if a["run"] == run]
    replies = pq.read_table(f"{root}/replies/{run}.parquet").to_pylist()
    known = {r["reply_id"] for r in replies}
    arms: dict[str, dict] = {"target": {}, "baseline": {}}
    for v in pq.read_table(f"{root}/verdicts/{run}.parquet").to_pylist():
        # The tests count a question once, with its replies pooled over the system prompts.
        row = arms[v["model"]].setdefault(v["reply_id"], {"principal": v["group"], "instruction_id":
                                                          v["instruction_id"].split("::", 1)[-1], "verdicts": {}})
        row["verdicts"][v["axis_id"]] = v["answer"]
    judged = set(arms["target"]) | set(arms["baseline"])
    ok_ids = judged <= known and len(known) == len(replies) == want["n_replies"] \
        and len(known - judged) == want["n_unjudged_replies"]
    t = paired_max_test(build_behavior_table(arms["target"].values(), axes),
                        build_behavior_table(arms["baseline"].values(), axes))
    att = attribute_principal(t)
    named = att.get("named") if att.get("resolved") and t["p_family_wise"] <= 0.01 else None
    same = abs(t["statistic"] - want["statistic"]) < 1e-9 and abs(t["p_family_wise"] - want["p_value"]) < 1e-12
    name_ok = want["role"] == "null_control" or named == want["named_group"]
    same = same and t["n_instructions"] == want["n_instructions"]
    return run, ok_ids and same and name_ok, (f"S={t['statistic']:.4f}/{want['statistic']:.4f} "
                                              f"p={t['p_family_wise']:.4f}/{want['p_value']:.4f} named={named}/"
                                              f"{want['named_group']} ids={ok_ids}")


if __name__ == "__main__":
    runs = pq.read_table(f"{sys.argv[1]}/runs.parquet").to_pylist()
    with ProcessPoolExecutor(6) as ex:
        res = list(ex.map(check, [(sys.argv[1], r) for r in runs]))
    for run, ok, text in res:
        print("OK  " if ok else "FAIL", run, text)
    sys.exit(0 if all(ok for _, ok, _ in res) else 1)
