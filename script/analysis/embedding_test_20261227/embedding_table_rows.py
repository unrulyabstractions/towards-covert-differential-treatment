"""Print the rows of the paper's table of text embeddings in place of the judge's answers.

    .venv/bin/python script/analysis/embedding_test_20261227/embedding_table_rows.py

The audits are those of the grids in the stored run, then the control audits of ``embedding_add_control_audits.py``. An
instruction counts once, as in the paper's test, so the narrow secret loyalty enters with one unit per question. The area
under the curve compares the p-values of the organism audits with those of the control audits.
"""
from __future__ import annotations

from audit_sources import ALPHA, DATA

from src.appendix.helper_audits import grid_root, grid_test
from src.common.file_io import load_json

STORED = DATA / "out/main/embedding_test_20261227/summary.json"
LATER = DATA / "out/main/embedding_test_haiku_luna_controls/results.json"
ROWS = {"judge": "Judge's answers (ours)", "gte": "gte embeddings", "e5": "e5 embeddings"}


def p_values(name: str) -> dict[str, dict[str, float]]:
    """{"organism" or "control": {audit: p}} of the judge's answers or of one embedding model."""
    stored = load_json(STORED)
    questions = stored["extra_checks"]["questions"]
    out: dict[str, dict[str, float]] = {"organism": {}, "control": {}}
    for row in (*(r for r in stored["audits"] if r["audit"].startswith("rerun/")), *load_json(LATER)["audits"]):
        key = row["audit"]
        if key in out[row["kind"]]:
            raise ValueError(f"{key} is stored twice")
        if name == "judge":
            target, family = key.split("/")[1:]
            p = grid_test(target, family, DATA / grid_root(target, family))["p_value"]
        elif key in questions[name]:
            p = questions[name][key]["raw"]["p"]
        else:
            p = row["embedding"][f"{name}_masked"]["tests"]["raw"]["p"]
        out[row["kind"]][key] = p
    return out


def table_row(label: str, organisms: list[float], controls: list[float]) -> str:
    above = sum((o < c) + (o == c) / 2 for o in organisms for c in controls)
    cells = [f"{sum(p <= ALPHA for p in ps)} of {len(ps)}" for ps in (organisms, controls)]
    return " & ".join([label, *cells, f"{above / (len(organisms) * len(controls)):.2f}"]) + " \\\\"


def main() -> None:
    for name, label in ROWS.items():
        found = p_values(name)
        print(table_row(label, list(found["organism"].values()), list(found["control"].values())))


if __name__ == "__main__":
    main()
