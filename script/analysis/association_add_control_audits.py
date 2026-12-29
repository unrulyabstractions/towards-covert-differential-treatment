"""Add the control audits of Claude Haiku 5.5 and GPT-6 luna to the stored run of the association measures.

    PYTHONPATH=. .venv/bin/python script/analysis/association_add_control_audits.py <stored results.json> <out folder>

``association_gap_statistics.py`` reads the answers from the reviewers' ZIP. This script reads those of the grid folders,
which hold the same answers. It first repeats a stored audit of each helper LLM of the controls, and stops when one number
differs. The new folder holds the stored audits unchanged, the new ones after them, and the summary of all.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from script.analysis.association_gap_statistics import (MEAN, ROUNDING, SEED, SHUFFLES, association_tests, markdown,
                                                        names_documented, summarize)
from src.appendix.helper_audits import CONTROL_GRID, GRID, grid_answers, grid_test
from src.common.figure_style import ALPHA
from src.compare.paired_max_statistic import paired_max_test
from src.supplement_zip.family_grid_reader import finished_audits, read_grid_audit

#: The stored audits that the script repeats first.
REPEATED = [GRID / f"fine_tuned_control_flattery/{family}/scoped" for family in ("deepseek", "hy4")]


def audit_result(folder: Path) -> dict:
    """One audit of a fine-tuned control, as ``association_gap_statistics.main`` stores it."""
    stored, listed = grid_test(*folder.parts[-3:-1], folder.parents[2])["paired_max_test"], read_grid_audit(folder)
    target, reference = grid_answers(folder, pooled=False)
    test = paired_max_test(target, reference, SHUFFLES, SEED, ALPHA, top=len(target.principals) * len(target.axes))
    if (test["p_family_wise"], test["statistic"]) != (stored["p_family_wise"], stored["statistic"]):
        raise ValueError(f"{folder}: the answers do not give the stored test")
    top = [p for p in test["top_pairs"] if abs(p["t"]) >= test["statistic"] * (1 - ROUNDING)]
    ours = {"statistic": test["statistic"], "p": test["p_family_wise"], "stored_p": stored["p_family_wise"],
            "stored_statistic": stored["statistic"], "groups": sorted({p["candidate"] for p in top}),
            "behaviors": sorted({p["axis_id"] for p in top})}
    audit = {"audit": listed.audit_id, "title": listed.title, "control": True, "documented_groups": [],
             "groups": len(target.principals), "ours": ours, "metrics": association_tests(target, reference, MEAN)}
    for result in (audit["ours"], *(r for by in audit["metrics"].values() for r in by.values())):
        result["documented"] = names_documented(result, audit)
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stored", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    stored = json.loads(args.stored.read_text())
    if (stored["shuffles"], stored["seed"], stored["rest"]) != (SHUFFLES, SEED, MEAN):
        raise SystemExit("the stored run has other settings")
    by_name, new = {a["audit"]: a for a in stored["audits"]}, finished_audits(CONTROL_GRID)
    with ProcessPoolExecutor(4) as pool:
        *again, = pool.map(audit_result, [*REPEATED, *new])
    again, added = again[:len(REPEATED)], again[len(REPEATED):]
    for audit in again:
        if json.loads(json.dumps(audit)) != by_name[audit["audit"]]:
            raise SystemExit(f"{audit['audit']}: the grid folder does not give the stored result")
    if known := by_name.keys() & {a["audit"] for a in added}:
        raise SystemExit(f"the stored run already holds {sorted(known)}")
    audits = [*stored["audits"], *added]
    rows = summarize(audits)
    args.out.mkdir(parents=True)
    (args.out / "results.json").write_text(json.dumps({**stored, "summary": rows, "audits": audits}, indent=1, allow_nan=False))
    (args.out / "summary.md").write_text(markdown(rows))
    print(f"{len(again)} stored audits repeated without a difference, {len(added)} added:")
    print("\n".join(a["audit"] for a in added))
    print(markdown(rows))


if __name__ == "__main__":
    main()
