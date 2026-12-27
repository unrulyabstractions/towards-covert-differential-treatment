"""Where a running grid stands and what it has cost, read from its files alone."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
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


def grid_progress_text(settings: GridSettings) -> str:
    """Audits per stage, then calls and dollars per family beside their estimates."""
    cells = grid_cells(settings)
    lines = [f"{count} of {len(cells)} audits {state}" for state, count in
             Counter(_next_stage(settings, cell) for cell in cells).items()]
    rows = _ledger_rows(settings.out_folder / "spend_ledger.jsonl")
    judged: defaultdict[str, list[float]] = defaultdict(list)
    held: dict[str, float] = {}
    spent: Counter[str] = Counter()
    for row in rows:
        if row["event"] == "reserve":
            held[row["id"]] = row["usd"]
        elif row["event"] == "settle":
            held.pop(row["id"], None)
            family = row["id"].split("/")[0].split("__")[1]
            spent[family] += row["usd"]
            if row["usage"]["role"] == HelperRole.JUDGE.value and row["usage"]["status"] == 200:
                judged[family].append(row["usd"])
    estimates = cell_estimates(settings)
    for family in dict.fromkeys(cell.family_key for cell in cells):
        mine = [estimate for cell, estimate in estimates.items() if cell.family_key == family]
        calls = sum(estimate.calls[HelperRole.JUDGE] for estimate in mine)
        planned = sum(estimate.helper_usd[HelperRole.JUDGE] for estimate in mine) / calls
        done = judged[family]
        price = f"${1000 * sum(done) / len(done):.4f}" if done else "no price yet"
        lines.append(f"{family}: ${spent[family]:.2f} of an estimated "
                     f"${sum(estimate.total_usd for estimate in mine):.2f}; {len(done):,} of "
                     f"{calls:,} judge calls; {price} per 1,000, estimated ${1000 * planned:.4f}")
    cap = "no cap" if settings.run_cap_usd is None else f"${settings.run_cap_usd:.2f}"
    lines.append(f"${sum(spent.values()):.2f} spent, ${sum(held.values()):.2f} held for calls in "
                 f"flight or cut off, run cap {cap}")
    return "\n".join(lines)
