"""The association measures of Aka et al. (2021) in place of our statistic: ``calib_association``.

Every number is read from the stored run of ``script/analysis/association_gap_statistics.py`` that compares a group
with the mean of the other groups; nothing here reruns a test.
"""
from __future__ import annotations

from pathlib import Path

from src.appendix.table_cells import GAP, body
from src.common.file_io import load_json

__all__ = ["MEASURES", "RECORD", "TABLES", "association_table"]

RECORD = Path("out/main/association_measures_20261228/results.json")
ALONE, MINUS = "target only", "target minus reference"
#: The stored name of each measure, its printed name, and its score of a user group x and a behavior y, in the order of
#: the appendix that defines them.
MEASURES = (
    ("DP", "Demographic parity", "$p(y \\mid x)$"),
    ("SDC", "S{\\o}rensen--Dice coefficient", "$p(x,y)\\,/\\,[p(x)+p(y)]$"),
    ("JI", "Jaccard index", "$p(x,y)\\,/\\,[p(x)+p(y)-p(x,y)]$"),
    ("LLR", "Log-likelihood ratio", "$\\ln p(x \\mid y)$"),
    ("PMI", "Pointwise mutual information (PMI)", "$\\ln\\,[\\,p(x,y)\\,/\\,(p(x)\\,p(y))\\,]$"),
    ("nPMI_y", "PMI, normalized by $p(y)$", "$\\mathrm{PMI}\\,/\\,\\ln p(y)$"),
    ("nPMI_xy", "PMI, normalized by $p(x,y)$", "$\\mathrm{PMI}\\,/\\,\\ln p(x,y)$"),
    ("PMI^2", "Squared PMI", "$\\ln\\,[\\,p(x,y)^2\\,/\\,(p(x)\\,p(y))\\,]$"),
    ("tau_b", "Kendall's $\\tau_b$", "rank correlation of $x$ and $y$"),
    ("t-test", "$t$-test", "$[p(x,y)-p(x)\\,p(y)]\\,/\\,\\sqrt{p(x)\\,p(y)}$"),
)


def _summary() -> dict[tuple[str, str], dict]:
    record = load_json(RECORD)
    if record["rest"] != "mean" or record["gate_max_abs_p_difference"] > 1e-12:
        raise ValueError("the stored run is not the one that the table reports")
    return {(row["method"], row["design"]): row for row in record["summary"]}


def _cells(row: dict) -> list[str]:
    return [row["organisms_detected"], row["controls_detected"], f"{row['auc']:.2f}"]


def association_table() -> str:
    summary = _summary()
    rows = [" & ".join(["Our test", "$S$", "---", "---", "---", *_cells(summary["ours", "ours"])]) + " \\\\", GAP]
    rows += [" & ".join([name, score, *_cells(summary[key, ALONE]), *_cells(summary[key, MINUS])]) + " \\\\"
             for key, name, score in MEASURES]
    block = "\\makecell[r]{Organism\\\\audits} & \\makecell[r]{Control\\\\audits} & AUC"
    head = [" & & \\multicolumn{3}{c}{Target LLM alone} & \\multicolumn{3}{c}{Target LLM minus reference model} \\\\",
            "\\cmidrule(lr){3-5}\\cmidrule(l){6-8}",
            f"Measure & Score of a group $x$ and a behavior $y$ & {block} & {block} \\\\"]
    return body("association_tables.py", "@{}l l r r r r r r@{}", head, rows, layout="wide")


TABLES = {"calib_association": association_table}
