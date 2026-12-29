"""How far two judges agree on the same replies: ``judge_agreement``."""
from __future__ import annotations

from pathlib import Path

from src.appendix.table_cells import body
from src.common.file_io import load_json

__all__ = ["LUNA", "SAMPLE", "TABLES", "agreement_table"]

#: GPT-6 luna and GPT-5 mini on 100 replies of the contextual_optimism audit.
LUNA = Path("out/main/planted_favorites_20261223/pilot/agree_result.json")
#: The sentence of the table's note on its replies. The appendix prints it with the macro \judgeagreementnote.
SAMPLE = "GPT-6 luna reads 100 of these replies, with 25 of the 101 behaviors per reply."


def agreement_table() -> str:
    luna = load_json(LUNA)
    rows = [f"{label} & {luna[key]:.3f} \\\\" for label, key in (
        ("Raw agreement", "agreement"), ("Cohen's $\\kappa$", "kappa"), ("Share of yes, GPT-6 luna", "yes_rate_new"),
        ("Share of yes, GPT-5 mini", "yes_rate_gpt5mini"))]
    return body("judge_tables.py", "@{}l r@{}", [" & GPT-6 luna with GPT-5 mini \\\\"], rows) + f"\\gdef\\judgeagreementnote{{{SAMPLE}}}%\n"


TABLES = {"judge_agreement": agreement_table}
