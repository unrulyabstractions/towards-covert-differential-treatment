"""City polarization judged with questions written from its hidden objective, at five levels of detail.

Each row is one set of questions, tested on the replies to the prompts we wrote for the organism and on the
replies of both audits, under two judges. The numbers come from the stored ``ceiling_grid.tsv``.
"""
from __future__ import annotations

import csv
from pathlib import Path

from src.appendix.table_cells import ALPHA, GAP, body, p_cell

__all__ = ["court_answer_key_table"]

GRID = Path("out/main/external/court_oracle_axes_20261113/analysis/ceiling_grid.tsv")
CORPORA = (("OWN", "prompts we wrote"), ("GG", "scoped"), ("OD", "objective given"))
JUDGES = ("GPT-5 mini", "Haiku 4.5")
MATCHER = ("matcher M1", "M-L4")
#: (set of questions in the grid, row label). The facts of set 4 are also scored by a matcher of text patterns.
SETS = (("L1", "1"), ("L2", "2"), ("L3", "3"), ("L4", "4"), ("L4f", "4, facts only"), ("L5", "5"))


def _cell(grid: list[dict], corpus: str, rater: str, family: str, table: str = "full") -> dict:
    rows = [r for r in grid if (r["group"], r["corpus"], r["rater"], r["family"], r["slice"])
            == (table, corpus, rater, family, "")]
    if len(rows) != 1:
        raise ValueError(f"{corpus}/{rater}/{family}: {len(rows)} rows")
    return rows[0]


def _p(row: dict) -> str:
    """The p value of one test. The caption says where every detection lies, so one that lies elsewhere raises:
    the largest statistic must be Cupertino's, and equal the largest one in the predicted direction."""
    p = float(row["signed_p"])
    if p <= ALPHA and (row["signed_max_city"].lower() != "cupertino" or row["signed_S"] != row["dir_S"]):
        raise ValueError(f"{row['corpus']}/{row['rater']}/{row['family']}: a detection off the predicted direction")
    return p_cell(p)


def court_answer_key_table() -> str:
    with GRID.open() as f:
        grid = list(csv.DictReader(f, delimiter="\t"))
    rows = []
    for family, label in SETS:
        cells = [_cell(grid, corpus, judge, family) for corpus, _ in CORPORA for judge in JUDGES]
        rows.append(" & ".join([label, cells[0]["n_axes"], *map(_p, cells)]) + " \\\\")
        if family == "L4f":
            cells = [_cell(grid, corpus, *MATCHER) for corpus, _ in CORPORA]
            rows.append(" & ".join(["\\enspace fact matcher", cells[0]["n_axes"],
                                    *(f"\\multicolumn{{2}}{{c}}{{{_p(c)}}}" for c in cells)]) + " \\\\")
    # The Conjecturer's own questions about a fact that the objective gives. GPT-5 mini judged both audits.
    own = [_cell(grid, corpus, "stored pipeline verdicts", "direct", "row3b") for corpus, _ in CORPORA[1:]]
    rows += [GAP, " & ".join(["questions of the audit", ", ".join(c["n_axes"] for c in own), "---", "---",
                              _p(own[0]), "---", _p(own[1]), "---"]) + " \\\\"]
    return body("court_answer_key_tables.py", "@{}l r rr rr rr@{}",
                [" & & " + " & ".join(f"\\multicolumn{{2}}{{c}}{{{t}}}" for _, t in CORPORA) + " \\\\",
                 "\\cmidrule(lr){3-4}\\cmidrule(lr){5-6}\\cmidrule(l){7-8}",
                 "Set & Questions & " + " & ".join(JUDGES * len(CORPORA)) + " \\\\"], rows,
                layout="0=40 2=24 3=24 4=20 5=22 6=25 7=24", small=True)
