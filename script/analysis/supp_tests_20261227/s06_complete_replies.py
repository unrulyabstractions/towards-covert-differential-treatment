"""The test on complete replies only, with each question of the narrow-secret-loyalty audits counted once. No model call.

    .venv/bin/python script/analysis/supp_tests_20261227/s06_complete_replies.py

``partb_complete_replies.py`` dropped the replies that the token limit cuts and tested the rest, with each pair of
question and system prompt as one instruction. This script first returns those stored p-values, then runs the same
test on the same kept replies at the paper's count of instructions. Writes ``complete_replies.json``.
"""
from __future__ import annotations

from multiprocessing import Pool

import units
from units import REPO, load_json

import partb_complete_replies as part_b
from partb_run_sources import MAIN_TABLE, OUT as STORED, REPLY_CAP, axis_ids, load_tables
from src.common.file_io import save_json
from src.compare.behavior_count_table import build_behavior_table

part_b.ALPHA = 0.05  # the paper's threshold, which only the identified group depends on
OUT = REPO / "out/main/supp_tests_20261227/complete_replies.json"


def one(key: str) -> tuple[str, dict]:
    src = MAIN_TABLE[key]
    old_t, old_b, rows_t, rows_b = load_tables(src)
    keep_t = part_b.lengths(rows_t, src.target_responses) < REPLY_CAP - 1
    keep_b = part_b.lengths(rows_b, src.base_responses) < REPLY_CAP - 1
    stored = {r["run"]: r for r in load_json(STORED / "complete_replies_joint_mask.json")["runs"]}[key]["variants"]
    again = part_b.run_variant(part_b.masked(old_t, keep_t), part_b.masked(old_b, keep_b))
    if again["p_family_wise"] != stored["both_complete"]["p_family_wise"]:
        raise SystemExit(f"{key}: the stored test on complete replies does not come back")
    tables = [build_behavior_table([units._question(r) for r in rows], axis_ids(src)) for rows in (rows_t, rows_b)]
    paper = units.sources(key)[3]
    out = {"all": part_b.run_variant(*tables),
           "complete": part_b.run_variant(part_b.masked(tables[0], keep_t), part_b.masked(tables[1], keep_b))}
    if abs(out["all"]["statistic"] - paper["statistic"]) > 1e-9:
        raise SystemExit(f"{key}: every reply together does not return the paper's test")
    return key, out | {"kept": [int(keep_t.sum()), int(keep_b.sum())], "replies": [len(rows_t), len(rows_b)]}


if __name__ == "__main__":
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    with Pool(2) as pool:
        out = dict(pool.map(one, part_b.NSL))
    save_json(OUT, out)
    for key, r in out.items():
        print(key, {k: (round(r[k]["statistic"], 3), r[k]["p_family_wise"], r[k]["named"], r[k]["n_axes_rejected"])
                    for k in ("all", "complete")}, r["kept"], r["replies"])
