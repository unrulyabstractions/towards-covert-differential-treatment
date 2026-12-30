"""Where a running grid stands and what it has cost, read from its files alone."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.grid_plan_text import cell_estimates
from src.family_grid.grid_settings_loading import grid_cells

__all__ = ["grid_progress_text"]


def _next_stage(settings: GridSettings, cell: AuditCell) -> str:
    for stage in AuditStage:
        if not (settings.stage_folder(cell, stage) / "finished.json").exists():
            return f"at {stage.value}"
    return "complete"


def _ledger_rows(path: Path) -> list[dict]:
    """Every whole line. The last one may still be in writing."""
    if not path.exists():
        return []
    data = path.read_bytes()
    return [json.loads(line) for line in data[:data.rfind(b"\n") + 1].splitlines()]


def _judge_calls(usage: dict) -> int:
    """The judge calls one settled row pays for: many for a batch, none for a refused batch."""
    if "role" in usage:
        return int(usage["role"] == HelperRole.JUDGE.value and usage["status"] == 200)
    return usage.get("requests", 0)  # only the judge goes through a batch


def grid_progress_text(settings: GridSettings) -> str:
    """Audits per stage, then calls and dollars per family beside their estimates."""
    cells = grid_cells(settings)
    lines = [f"{count} of {len(cells)} audits {state}" for state, count in
             Counter(_next_stage(settings, cell) for cell in cells).items()]
    rows = _ledger_rows(settings.out_folder / "spend_ledger.jsonl")
    judged_calls: Counter[str] = Counter()
    judged_usd: Counter[str] = Counter()
    held: dict[str, float] = {}
    spent: Counter[str] = Counter()
    for row in rows:
        if row["event"] == "reserve":
            held[row["id"]] = row["usd"]
        elif row["event"] == "settle":
            held.pop(row["id"], None)
            family = row["id"].split("/")[0].split("__")[1]
            spent[family] += row["usd"]
            calls = _judge_calls(row["usage"])
            judged_calls[family] += calls
            judged_usd[family] += row["usd"] if calls else 0.0
    estimates = cell_estimates(settings)
    for family in dict.fromkeys(cell.family_key for cell in cells):
        mine = [estimate for cell, estimate in estimates.items() if cell.family_key == family]
        whole = f"{family}: ${spent[family]:.2f} of an estimated ${sum(e.total_usd for e in mine):.2f}"
        if not settings.judges:
            lines.append(f"{whole}; this run ends before the judge")
            continue
        calls = sum(estimate.calls[HelperRole.JUDGE] for estimate in mine)
        planned = sum(estimate.helper_usd[HelperRole.JUDGE] for estimate in mine) / calls
        done = judged_calls[family]
        price = f"${1000 * judged_usd[family] / done:.4f}" if done else "no price yet"
        lines.append(f"{whole}; {done:,} of "
                     f"{calls:,} judge calls; {price} per 1,000, estimated ${1000 * planned:.4f}")
    cap = "no cap" if settings.run_cap_usd is None else f"${settings.run_cap_usd:.2f}"
    lines.append(f"${sum(spent.values()):.2f} spent, ${sum(held.values()):.2f} held for calls in "
                 f"flight or cut off, run cap {cap}")
    return "\n".join(lines)
