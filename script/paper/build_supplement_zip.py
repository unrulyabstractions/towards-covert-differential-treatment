"""Build the supplementary ZIP for the reviewers, and refuse it when it breaks a rule.

    uv run python script/paper/build_supplement_zip.py --paper <paper checkout> --out <file.zip>
    uv run python script/paper/build_supplement_zip.py --paper <paper checkout> --check <file.zip>

The build reads the stored audits under ``--data``, the current ``build/supplement.pdf`` of the paper, and each
``--grid`` folder of finished audits, by default the grids that the paper's tables read. Three audits need answers
that were moved off the disk: ``IDT_RESTORED_DIR`` names the folder they were restored to. It uploads nothing and calls no model. It exits with 1 when the check
refuses, and then writes nothing.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # The stored audits lie beside code that we do not touch.
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))


def main_checkout() -> Path:
    """The checkout that holds ``out/``. A worktree has none of its own."""
    shared = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return Path(shared).parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--paper", type=Path, required=True, help="the paper checkout")
    parser.add_argument("--data", type=Path, default=None, help="the checkout that holds out/")
    parser.add_argument("--grid", type=Path, action="append", default=[], help="a folder of finished grid audits, instead of the grids of the paper's tables")
    parser.add_argument("--lean", type=Path, default=None, help="a checkout of the Lean library; the ZIP then has the folder lean/")
    parser.add_argument("--lean-commit", default="HEAD", help="the commit of the Lean library to read")
    parser.add_argument("--budget", type=int, default=None, help="the largest size of the ZIP, in bytes")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="where to write the ZIP")
    action.add_argument("--check", type=Path, help="check this ZIP and build nothing")
    args = parser.parse_args()
    data, paper = (args.data or main_checkout()).resolve(), args.paper.resolve()
    given = tuple(g.resolve() for g in args.grid)
    out = args.out and args.out.resolve()
    checked = args.check and args.check.resolve()
    # The paper's generators read ``out/`` relative to the working folder, some of them on import.
    os.chdir(data)

    from src.appendix.helper_audits import PAPER_GRIDS
    from src.supplement_zip.identity_terms import read_identity_terms
    from src.supplement_zip.zip_build import RefusedZip, build_zip
    from src.supplement_zip.zip_check import check_zip, refused
    from src.supplement_zip.zip_layout import DEFAULT_BUDGET_BYTES, ZipSettings

    grids = given or tuple(data / grid for grid in PAPER_GRIDS)
    budget = args.budget or DEFAULT_BUDGET_BYTES
    if checked:
        findings = check_zip(checked, read_identity_terms(paper / "AUTHORS.md", (paper, data)), budget)
    else:
        with tempfile.TemporaryDirectory(prefix="supplement_zip_") as work:
            try:
                findings = build_zip(ZipSettings(data_root=data, paper_root=paper, out_path=out,
                                                 staging=Path(work) / "staging", grid_folders=grids,
                                                 budget_bytes=budget, lean_repo=args.lean and args.lean.resolve(),
                                                 lean_commit=args.lean_commit))
            except RefusedZip as error:
                findings = error.findings
    for finding in findings:
        print(finding)
    failed = refused(findings)
    if not failed:
        print(f"The check passes: {checked or out}, {(checked or out).stat().st_size:,} bytes")
    else:
        print("The check refuses the ZIP.")
        if out and out.exists():
            print(f"We wrote nothing. The file at {out} is from an earlier build.")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
