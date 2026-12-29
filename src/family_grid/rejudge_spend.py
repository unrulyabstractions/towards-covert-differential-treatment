"""What a re-judging has spent so far, its gates included. Only reads."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from src.family_grid.audit_cell_records import GridSettings
from src.family_grid.grid_plan_text import cell_estimates
from src.family_grid.run_watch_limits import WatchLimits
from src.family_grid.run_watch_spend import StageSpend, ledger_by_stage
from src.family_grid.stored_stage_copying import judge_of_rejudging

__all__ = ["RejudgeSpend", "rejudge_spend"]


@dataclass(frozen=True)
class RejudgeSpend:
    """The spend of one judge as text, and what it says about the estimate."""

    text: str
    settled_calls: int
    #: A call costs more than the limits allow over its estimate.
    over_estimate: bool


def _ledger_line(name: str, stages: Collection[StageSpend], cap_usd: float | None,
                 usd_per_call: float, limits: WatchLimits) -> tuple[str, int, bool]:
    settled = sum(stage.settled_usd for stage in stages)
    held = sum(stage.held_usd for stage in stages)
    calls = sum(stage.settled_calls for stage in stages)
    cap = "no cap" if cap_usd is None else f"the ${cap_usd:.2f} cap"
    line = f"{name}: ${settled:.4f} settled in {calls:,} calls and ${held:.4f} held, of {cap}"
    if not calls:
        return line, 0, False
    over = (calls >= limits.min_calls_for_a_share
            and settled / calls > limits.max_spend_over_estimate * usd_per_call)
    line += (f". A thousand calls cost ${1000 * settled / calls:.4f}, "
             f"estimated ${1000 * usd_per_call:.4f}")
    return ("OVER THE ESTIMATE " if over else "") + line, calls, over


def rejudge_spend(settings: GridSettings, gates_root: Path, limits: WatchLimits) -> RejudgeSpend:
    """Both ledgers of one judge. All of its gates come first, and they have a ledger of their own."""
    judge = judge_of_rejudging(settings)
    estimates = cell_estimates(settings).values()
    usd_per_call = (sum(estimate.total_usd for estimate in estimates)
                    / sum(sum(estimate.calls.values()) for estimate in estimates))
    lines, settled_calls, over_estimate = [], 0, False
    for name, path, cap_usd in (
            ("gates", gates_root / judge / "ledger.jsonl", settings.gates_cap_usd),
            ("judge", settings.out_folder / "spend_ledger.jsonl", settings.run_cap_usd)):
        line, calls, over = _ledger_line(f"{judge}, {name}", ledger_by_stage(path).values(), cap_usd,
                                         usd_per_call, limits)
        lines.append(line)
        settled_calls += calls
        over_estimate |= over
    return RejudgeSpend("\n".join(lines), settled_calls, over_estimate)
