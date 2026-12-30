"""The size and the cost of one audit, for the table of the appendix on the audits' settings.

The audits are those of ``full_pipeline.body_records``. The size comes from the stored test and settings of each audit,
and a size that differs between two audits is refused, because the table has one value per row. The cost comes from the
spend ledger of the folder that holds the audit. A ledger names the audit and the stage of every call. The cost holds each
call of the four stages that reach an LLM through an API, failed calls and repeated calls included. It leaves out the
rented GPUs of the target and the reference model, because one GPU box serves many audits. The caption stays in the paper.
"""

from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path
from statistics import median

from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import DEEPSEEK, GRID_FAMILIES, HAIKU55, HY4, LUNA
from src.appendix.table_cells import body
from src.common.file_io import load_json

__all__ = ["STAGES", "audit_costs", "audit_size", "audit_size_table"]

SOURCE = "audit_size_table.py"
#: The stages of an audit that reach an LLM through an API, as a ledger names them.
STAGES = ("elicit", "promptset", "conjecture", "judge")
#: The color of each helper LLM in the paper's preamble, the one of the figure of the agreement between two judges.
COLORS = {HAIKU55: "haikucolor", LUNA: "lunacolor", DEEPSEEK: "deepseekcolor", HY4: "hycolor"}


def _folder(record: dict) -> Path:
    """<grid>/<target>/<family>/scoped, the folder of one audit."""
    return Path(record["source"]).parents[1]


def _size(record: dict) -> dict[str, int]:
    folder = _folder(record)
    return {"User groups": record["n_groups"], "Instructions": record["n_instructions"],
            "Replies per prompt": load_json(folder / "cell.json")["sizes"]["replies_per_prompt"],
            "Behaviors": record["n_behaviors"],
            "Shuffles": load_json(folder / "test/result.json")["paired_max_test"]["n_permutations"]}


def audit_size() -> dict[str, int]:
    """{row: value}, the same for every audit."""
    first, *others = (_size(r) for r in body_records())
    if any(size != first for size in others):
        raise ValueError("the audits differ in size, and the table has one value per row")
    return first


@lru_cache(maxsize=None)
def _spent(ledger: Path) -> tuple[dict[str, float], dict[str, float]]:
    """({stage: dollars} over the settled calls of one ledger, {stage: the most that its other calls can have cost}).

    A stage reads ``<target>__<family>__scoped/<stage>``. A call has no cost while it runs, or when a restart cut it off.
    """
    held: dict[str, tuple[str, float]] = {}
    spent: dict[str, float] = defaultdict(float)
    with ledger.open() as lines:
        for line in lines:
            row = json.loads(line)
            if row["event"] == "reserve":
                held[row["id"]] = row["stage"], row["usd"]
            elif row["event"] == "settle":
                spent[held.pop(row["id"])[0]] += row["usd"]
    bound: dict[str, float] = defaultdict(float)
    for stage, usd in held.values():
        bound[stage] += usd
    return dict(spent), dict(bound)


def audit_costs() -> dict[str, list[float]]:
    """{helper LLM: the dollars of each of its audits}. An audit without a cost for every stage is refused.

    So is an audit whose calls without a cost can add half a cent or more, the precision of the table.
    """
    out: dict[str, list[float]] = {helper: [] for helper in GRID_FAMILIES.values()}
    for record in body_records():
        folder = _folder(record)
        (spent, bound), name = _spent(folder.parents[2] / "spend_ledger.jsonl"), "__".join(folder.parts[-3:])
        if (unknown := sum(bound.get(f"{name}/{stage}", 0.0) for stage in STAGES)) >= 0.005:
            raise ValueError(f"{folder}: calls of up to ${unknown:.3f} have no cost")
        stages = [spent.get(f"{name}/{stage}", 0.0) for stage in STAGES]
        if not all(stages):
            raise ValueError(f"{folder}: its ledger has no cost for one stage")
        out[record["helper"]].append(sum(stages))
    return out


def audit_size_table() -> str:
    """The size on the left and the cost with each helper LLM on the right, in one block of rows."""
    size = [f"{row} & {value:,}".replace(",", "{,}") for row, value in audit_size().items()]
    cost = [f"\\helperdot{{{COLORS[helper]}}}{helper} & \\${median(costs):.2f}" for helper, costs in audit_costs().items()]
    rows = [f"{left} & {right} \\\\" for left, right in zip_longest(size, cost, fillvalue=" & ")]
    return body(SOURCE, "l r >{\\hspace{5pt}}l r", ["\\headrow\\headone Size & Value & Helper LLM & Median API cost \\\\"], rows)
