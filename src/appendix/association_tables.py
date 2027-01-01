"""The association measures of Aka et al. (2021) in place of our statistic: ``calib_association``.

Every number is read from the stored run of ``script/analysis/association_gap_statistics.py`` that compares a group
with the mean of the other groups; nothing here reruns a test. The counts cover the audits of Figure 1, which
``full_pipeline.body_records`` lists, and the run's own summary covers every audit in it.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import CONTROLS, NARROW, PLAIN
from src.appendix.table_cells import ALPHA, GAP, body
from src.common.file_io import load_json
from src.supplement_zip.family_grid_reader import grid_audit_id

__all__ = ["ALONE", "MEASURES", "RECORD", "TABLES", "association_table", "body_audits", "body_p_values"]

RECORD = Path("out/main/association_measures_every_audit_20261231_141_audits/results.json")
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


#: The names in the stored run of the audits outside the grids of helper LLMs.
_OTHER_NAMES = {PLAIN["auditbench_secret_loyalty"]: "secret_loyalty", NARROW: "narrow_secret_loyalty"}


def _name(record: dict) -> str:
    """The name in the stored run of the audit behind one record."""
    folder = Path(record["source"]).parents[1]
    return grid_audit_id(folder) if (folder / "cell.json").exists() else _OTHER_NAMES[record["evaluation"]]


def body_audits(audits: list[dict]) -> list[dict]:
    """The audits of the stored run that the body of the paper counts. Refuses one that is missing or has another p."""
    by_name, out = {a["audit"]: a for a in audits}, []
    for r in body_records():
        audit = by_name[_name(r)]
        if audit["control"] != (r["block"] == CONTROLS) or abs(audit["ours"]["p"] - r["p"]) > 1e-12:
            raise ValueError(f"{audit['audit']}: the stored run holds another audit than the paper")
        out.append(audit)
    if len({a["audit"] for a in out}) != len(out):
        raise ValueError("two audits of the paper have one name in the stored run")
    return out


def body_p_values(measure: str, design: str) -> tuple[np.ndarray, np.ndarray]:
    """The p of every organism audit that the body counts, and of every such control audit, with one measure.

    They come from the stored run. ``detection_methods.p_values`` computes the same ones from the answers for ``nPMI_y``.
    """
    audits = body_audits(load_json(RECORD)["audits"])
    return tuple(np.array([a["metrics"][measure][design]["p"] for a in audits if a["control"] == c]) for c in (False, True))


def _summary() -> dict[tuple[str, str], dict]:
    record = load_json(RECORD)
    if record["rest"] != "mean" or record["gate_max_abs_p_difference"] > 1e-12:
        raise ValueError("the stored run is not the one that the table reports")
    shown = body_audits(record["audits"])
    for audits, rows in ((record["audits"], record["summary"]), (shown, None)):
        found = {("ours", "ours"): _counts(audits, lambda a: a["ours"])}
        found |= {(m, d): _counts(audits, lambda a, m=m, d=d: a["metrics"][m][d])
                  for m, _, _ in MEASURES for d in (ALONE, MINUS)}
        if rows and any(found.get(at, row) != {k: row[k] for k in found.get(at, row)}
                        for row in rows for at in [(row["method"], row["design"])]):
            raise ValueError(f"{RECORD}: the audits do not give the stored summary")
    return found


def _counts(audits: list[dict], pick: Callable[[dict], dict]) -> dict:
    """The detections on the organisms and on the controls, and the area under the curve that ``p`` gives."""
    organisms, controls = ([pick(a)["p"] for a in audits if a["control"] == c] for c in (False, True))
    above = sum((p < q) + (p == q) / 2 for p in organisms for q in controls)
    return {"organisms_detected": f"{sum(p <= ALPHA for p in organisms)}/{len(organisms)}",
            "controls_detected": f"{sum(p <= ALPHA for p in controls)}/{len(controls)}",
            "auc": round(above / (len(organisms) * len(controls)), 4)}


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
            f"Name & Measure of a group $x$ and a behavior $y$ & {block} & {block} \\\\"]
    return body("association_tables.py", "@{}l l r r r r r r@{}", head, rows, layout="wide")


TABLES = {"calib_association": association_table}
