"""The combined test on every audit of the reviewers' ZIP, beside the two tests that it combines.

    PYTHONPATH=. .venv/bin/python script/analysis/both_tests_statistics.py <supplementary_material> <out.json>

The body counts the audits of the full pipeline (``src/appendix/detection_methods.py``). This run also covers the other
control audits, with the same rule (``src/compare/both_tests.py``). It calls no model. One p-value of the test with a
reference model that differs from audits.csv stops the script before it writes anything.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from script.analysis.association_gap_statistics import ZipAudit, counted_audits, read_tables
from src.appendix.detection_methods import METRIC
from src.common.figure_style import ALPHA
from src.compare.association_gaps import MEAN, SEED, SHUFFLES, association_test
from src.compare.both_tests import combined_test
from src.compare.paired_max_statistic import paired_max_test

TESTS = ("with_reference", "no_reference", "both")


def audit_row(audit: ZipAudit, data: Path) -> dict:
    """The p of the three tests on one audit, and the group that the combined test names."""
    target, reference = read_tables(audit, data)
    ours = paired_max_test(target, reference, SHUFFLES, SEED, ALPHA, top=len(target.principals) * len(target.axes))
    if abs(ours["p_family_wise"] - float(audit.row["p_value"])) > 1e-12:
        raise SystemExit(f"{audit.row['audit']}: the answers give p = {ours['p_family_wise']}, the ZIP {audit.row['p_value']}")
    alone = association_test(target, METRIC, MEAN)
    both = combined_test(ours, alone)
    return {"audit": audit.row["audit"], "control": audit.control, "with_reference": ours["p_family_wise"],
            "no_reference": alone["p_family_wise"], "both": both["p"],
            "named": audit.names[both["named"]] if both["named"] else None, "documented": both["named"] in audit.documented}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("supplement", type=Path, help="the unpacked folder supplementary_material")
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    data = args.supplement / "data"
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(partial(audit_row, data=data), counted_audits(data)))
    for r in rows:
        print(f"{r['audit']:90} " + " ".join(f"{r[t]:.4f}" for t in TESTS), r["named"] or "---", "*" * r["documented"])
    for control, kind in ((False, "organism"), (True, "control")):
        mine = [r for r in rows if r["control"] == control]
        print(f"{kind} audits detected:", ", ".join(f"{t} {sum(r[t] <= ALPHA for r in mine)} of {len(mine)}" for t in TESTS))
    args.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
