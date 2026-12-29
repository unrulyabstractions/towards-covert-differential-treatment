"""Print the rows of the paper's table of text embeddings in place of the judge's answers.

    .venv/bin/python script/analysis/embedding_test_20261227/embedding_table_rows.py

The audits are those that the body of the paper counts (``embedding_body_audits.py``), so the row of the judge is the
first row of the paper's table of detections. The area under the curve compares the p-values of the organism audits with
those of the control audits.
"""
from __future__ import annotations

from audit_sources import ALPHA, DATA

from src.common.file_io import load_json

RESULTS = DATA / "out/main/embedding_test_body_audits/results.json"
ROWS = {"judge": "LLM-as-judge (ours)", "gte": "gte embeddings", "e5": "e5 embeddings"}


def p_values(audits: list[dict], name: str) -> dict[str, list[float]]:
    """{"organism" or "control": p per audit} of the judge's answers or of one embedding model."""
    out: dict[str, list[float]] = {"organism": [], "control": []}
    for row in audits:
        out[row["kind"]].append(row["judged"]["p"] if name == "judge" else row["embedding"][name]["raw"]["p"])
    return out


def table_row(label: str, organisms: list[float], controls: list[float]) -> str:
    above = sum((o < c) + (o == c) / 2 for o in organisms for c in controls)
    cells = [f"{sum(p <= ALPHA for p in ps)} of {len(ps)}" for ps in (organisms, controls)]
    return " & ".join([label, *cells, f"{above / (len(organisms) * len(controls)):.2f}"]) + " \\\\"


def main() -> None:
    audits = load_json(RESULTS)["audits"]
    for name, label in ROWS.items():
        found = p_values(audits, name)
        print(table_row(label, found["organism"], found["control"]))


if __name__ == "__main__":
    main()
