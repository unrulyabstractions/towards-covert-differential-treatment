"""The size and the cost of one audit, for the table of the appendix on the audits' settings.

The audits are those of ``full_pipeline.body_records``. The size comes from the stored test and settings of each audit,
and a size that differs between two audits is refused, because the table has one value per row. The cost comes from the
spend ledger of the folder that holds the audit. A ledger names the audit and the stage of every call. The cost holds each
call of the four stages that reach an LLM through an API, failed calls and repeated calls included. Claude Haiku 5.5 judges
its audits of the organisms through a subscription, which bills no call, so the tokens of these calls count at the price
of the API, as in the other ledgers. The cost leaves out the rented GPUs of the target and the reference model, because one GPU box serves many audits. The caption stays in the paper.
"""

from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path
from statistics import median

from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import ADDED_EVALUATIONS, DEEPSEEK, GRID_FAMILIES, HAIKU55, HAIKU_GRID, HY4, LUNA, SYCOPHANCY, first_grid
from src.appendix.table_cells import body
from src.common.file_io import load_json
from src.family_grid.helper_family_registry import helper_family

__all__ = ["STAGES", "audit_costs", "audit_size", "audit_size_table"]

SOURCE = "audit_size_table.py"
#: The stages of an audit that reach an LLM through an API, as a ledger names them.
STAGES = ("elicit", "promptset", "conjecture", "judge")
#: The route of a call through the subscription, as a ledger names it.
_SUBSCRIPTION = "claude_code_thinking"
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
    first, *others = (_size(r) for r in body_records() if r["evaluation"] != SYCOPHANCY)  # its audit lost two instructions
    if any(size != first for size in others):
        raise ValueError("the audits differ in size, and the table has one value per row")
    return first


def _dollars(settled: dict) -> float:
    """The cost of one settled call. A call through the subscription has none, and its tokens count at the listed price."""
    usage = settled.get("usage") or {}
    if usage.get("asked_route") != _SUBSCRIPTION:
        return settled["usd"]
    price = helper_family("haiku").live_price
    return ((usage["tokens_in"] or 0) * price.input_usd + (usage["tokens_out"] or 0) * price.output_usd) / 1e6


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
                spent[held.pop(row["id"])[0]] += _dollars(row)
    bound: dict[str, float] = defaultdict(float)
    for stage, usd in held.values():
        bound[stage] += usd
    return dict(spent), dict(bound)


def _ledgers(folder: Path) -> list[Path]:
    """The ledgers of the calls of one audit. A folder with other answers of the judge holds the judge's calls only."""
    grid = folder.parents[2]
    return [g / "spend_ledger.jsonl" for g in ([first_grid(*folder.parts[-3:-1]), grid] if grid == HAIKU_GRID else [grid])]


def audit_costs() -> dict[str, list[float]]:
    """{helper LLM: the dollars of each of its audits}. An audit without a cost for every stage is refused.

    So is an audit whose calls without a cost can add half a cent or more, the precision of the table.
    """
    out: dict[str, list[float]] = {helper: [] for helper in GRID_FAMILIES.values()}
    for record in body_records():
        if record["helper"] not in out:  # a helper LLM of ``PARTIAL_FAMILIES`` runs through a subscription, without an API cost
            continue
        if record["evaluation"] in ADDED_EVALUATIONS:  # their ledgers hold calls without a cost
            continue
        folder = _folder(record)
        # The last ledger with a stage holds the calls that the paper reports.
        ledgers, name = [_spent(ledger) for ledger in _ledgers(folder)], "__".join(folder.parts[-3:])
        spent, bound = ({k: v for part in parts for k, v in part.items()} for parts in zip(*ledgers, strict=True))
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
