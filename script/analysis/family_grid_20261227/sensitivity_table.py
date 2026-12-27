"""Recompute the test of every stored audit under each variant of its inputs.

    python -m script.analysis.family_grid_20261227.sensitivity_table \\
        --grid out/main/family_grid --out out/main/family_grid_checks_20261227

It reads stored files only and calls no model. See the README in this folder.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from script.analysis.family_grid_20261227.independent_statistic_check import check_against_results
from script.analysis.family_grid_20261227.numbered_answer_decoding import recover_numbered_answers
from script.analysis.family_grid_20261227.sensitivity_report_files import (write_csv,
                                                                           write_markdown)
from script.analysis.family_grid_20261227.stored_audit_loading import list_audits, load_audit
from script.analysis.family_grid_20261227.variant_test_runs import (
    run_all_variants, run_complete_replies_on_shared_prompts)


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=1), encoding="utf-8")


def build_sensitivity_table(grid: Path, out: Path) -> dict:
    """Write the five output files and return the results per audit."""
    grid, out = Path(grid).resolve(), Path(out).resolve()
    if out.is_relative_to(grid):
        raise ValueError("the output folder must be outside the stored grid")
    audits = list_audits(grid)
    if not audits:
        raise ValueError(f"no stored audit under {grid}")
    results, shared, decoding, permutations = {}, {}, {}, set()
    for target, family in audits:
        key = f"{target}/{family}"
        audit = load_audit(grid, target, family)
        permutations.add(audit["stored_test"]["n_permutations"])
        recovered, stats, leftover = recover_numbered_answers(audit)
        decoding[key] = {"stats": stats, "other": leftover}
        with tempfile.TemporaryDirectory() as scratch:
            results[key] = run_all_variants(audit, key, recovered, Path(scratch))
            shared[key] = run_complete_replies_on_shared_prompts(audit, Path(scratch))
        print(key, {v: x.get("p", "not computable") for v, x in results[key].items()}, flush=True)
    if len(permutations) != 1:
        raise ValueError(f"the stored tests use different permutation counts: {permutations}")
    out.mkdir(parents=True, exist_ok=True)
    _write_json(out / "results.json", results)
    _write_json(out / "v4_shared.json", shared)
    _write_json(out / "decode_report.json", decoding)
    write_markdown(out / "table.md", results, shared, decoding, permutations.pop())
    write_csv(out / "table.csv", results, shared)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--grid", type=Path, required=True, help="the stored audits, read only")
    parser.add_argument("--out", type=Path, required=True, help="the folder for the five outputs")
    parser.add_argument("--check", action="store_true",
                        help="recompute five results with a separate implementation of the test")
    args = parser.parse_args()
    results = build_sensitivity_table(args.grid, args.out)
    if args.check and not check_against_results(args.grid, results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
