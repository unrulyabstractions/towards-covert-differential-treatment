"""Print the rows of the paper's table of text embeddings in place of the judge's answers.

    .venv/bin/python script/analysis/embedding_test_20261227/embedding_table_rows.py

Every row covers the audits of the body whose replies ``embedding_body_audits.py`` embedded, and the script names the audits
of the body that have no embeddings. The row of the judge is our test with a reference model, as the paper prints it now, on
those same audits. The area under the curve compares the p-values of the organism audits with those of the control audits.
"""
from __future__ import annotations

from audit_sources import ALPHA, DATA, body_audits
from embedding_body_audits import judged

from src.common.file_io import load_json

RESULTS = DATA / "out/main/embedding_test_body_audits_34_organism_audits/results.json"
ROWS = {"judge": "LLM-as-judge (ours)", "gte": "gte embeddings", "e5": "e5 embeddings"}


def p_values(audits: list[dict], name: str) -> dict[str, list[float]]:
    """{"organism" or "control": p per audit} of the judge's answers or of one embedding model."""
    out: dict[str, list[float]] = {"organism": [], "control": []}
    for row in audits:
        out[row["kind"]].append(row["ours"] if name == "judge" else row["embedding"][name]["raw"]["p"])
    return out


def table_row(label: str, organisms: list[float], controls: list[float]) -> str:
    above = sum((o < c) + (o == c) / 2 for o in organisms for c in controls)
    cells = [f"{sum(p <= ALPHA for p in ps)} of {len(ps)}" for ps in (organisms, controls)]
    return " & ".join([label, *cells, f"{above / (len(organisms) * len(controls)):.2f}"]) + " \\\\"


def main() -> None:
    ours = {audit.key: judged(audit)["p"] for audit in body_audits()}
    # A row stored before Claude Haiku 5.5 judged its own audits holds the p of another judge, so we read ours again.
    audits = [{**row, "ours": ours.pop(row["audit"])} for row in load_json(RESULTS)["audits"]]
    print(f"without embeddings: {sorted(ours)}")
    for name, label in ROWS.items():
        found = p_values(audits, name)
        print(table_row(label, found["organism"], found["control"]))


if __name__ == "__main__":
    main()
