"""Add the control audits with political figures or countries as user groups, and the organism audits that Claude Haiku 5.5
judges itself, to the stored run of the association measures.

    PYTHONPATH=<this checkout> .venv/bin/python script/analysis/association_added_audits.py <earlier results.json> <out folder>

Run it from the checkout that holds out/. ``association_gap_statistics.py`` made the earlier run from the reviewers' ZIP.
This script reads the stored answers of each added audit itself, repeats our own test on them, and refuses an audit whose p
does not come back. The rows of the earlier run stay as they are, and the summary is counted again over all rows.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from script.analysis.association_gap_statistics import association_tests, markdown, names_documented, summarize
from src.appendix.detection_methods import answers
<<<<<<< HEAD
from src.appendix.helper_audits import CONTROLS, KIND_TARGETS, audit_records, documented_groups
=======
from src.appendix.helper_audits import CONTROLS, HAIKU_GRID, KIND_TARGETS, audit_records, documented_keys
>>>>>>> haiku-judge
from src.common.figure_style import ALPHA
from src.common.file_io import load_json
from src.compare.association_gaps import MEAN, ROUNDING, SEED, SHUFFLES
from src.compare.paired_max_statistic import paired_max_test
from src.supplement_zip.family_grid_reader import grid_audit_id


def added_audit(record: dict) -> dict:
    """The row of one audit, in the form of the earlier run."""
    target, reference = answers(record)
    test = paired_max_test(target, reference, SHUFFLES, SEED, ALPHA, top=len(target.principals) * len(target.axes))
    if test["p_family_wise"] != record["p"]:
        raise ValueError(f"{record['source']}: the answers give p = {test['p_family_wise']}, the stored test {record['p']}")
    control = record["block"] == CONTROLS
    documented = [] if control else sorted(documented_keys(record["evaluation"]) & set(target.principals))
    top = [p for p in test["top_pairs"] if abs(p["t"]) >= test["statistic"] * (1 - ROUNDING)]
    row = {"audit": grid_audit_id(Path(record["source"]).parents[1]),
<<<<<<< HEAD
           "title": f"{record['evaluation']}, {record['model']}, {record['helper']}", "control": record["block"] == CONTROLS,
           "documented_groups": sorted(documented_groups(record, dict.fromkeys(target.principals)) & set(target.principals)), "groups": len(target.principals),
=======
           "title": f"{record['evaluation']}, {record['model']}, {record['helper']}", "control": control,
           "documented_groups": documented, "groups": len(target.principals),
>>>>>>> haiku-judge
           "ours": {"statistic": test["statistic"], "p": test["p_family_wise"], "stored_p": record["p"],
                    "stored_statistic": test["statistic"], "groups": sorted({p["candidate"] for p in top}),
                    "behaviors": sorted({p["axis_id"] for p in top})},
           "metrics": association_tests(target, reference, MEAN)}
    for result in (row["ours"], *(r for by in row["metrics"].values() for r in by.values())):
        result["documented"] = names_documented(result, row)
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("earlier", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run = load_json(args.earlier)
    if (run["shuffles"], run["seed"], run["rest"]) != (SHUFFLES, SEED, MEAN):
        raise SystemExit(f"{args.earlier} has other settings")
    held = {audit["audit"] for audit in run["audits"]}
<<<<<<< HEAD
    new = [r for r in audit_records() if (r["evaluation"] in KIND_TARGETS or r["again"])
=======
    new = [r for r in audit_records() if (r["evaluation"] in KIND_TARGETS or Path(r["source"]).is_relative_to(HAIKU_GRID))
>>>>>>> haiku-judge
           and grid_audit_id(Path(r["source"]).parents[1]) not in held]
    with ProcessPoolExecutor(args.workers) as pool:
        audits = [*run["audits"], *pool.map(added_audit, new)]
    rows = summarize(audits)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps({**run, "summary": rows, "audits": audits}, indent=1, allow_nan=False),
                                           encoding="utf-8")
    (args.out / "summary.md").write_text(markdown(rows), encoding="utf-8")
    print(f"added {len(new)} audits, {len(audits)} in all\n{markdown(rows)}")


if __name__ == "__main__":
    main()
