"""Folds the spend ledger once, and sets each stage's dollars against its estimate."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.cell_cost_estimate import CellCostEstimate
from src.family_grid.grid_plan_text import _STAGE_OF_ROLE, _stage_dollars, cell_estimates
from src.family_grid.run_watch_files import whole_rows
from src.family_grid.run_watch_limits import WatchFigure, WatchLimits

__all__ = ["StagePlan", "StageSpend", "ledger_by_stage", "run_spend_figure", "spend_figure",
           "stage_plans"]


@dataclass
class StageSpend:
    """Dollars of one stage. ``held_usd`` is the bound of calls that are not settled."""

    settled_usd: float = 0.0
    held_usd: float = 0.0
    settled_calls: int = 0


@dataclass(frozen=True)
class StagePlan:
    """The calls and dollars one stage of one audit was estimated at."""

    calls: int = 0
    usd: float = 0.0


def ledger_by_stage(path: Path) -> dict[str, StageSpend]:
    """Every stage's spend by its ledger id. A batch settles all its calls in one row."""
    stages: defaultdict[str, StageSpend] = defaultdict(StageSpend)
    held: dict[str, float] = {}
    for row in whole_rows(path):
        if row["event"] == "reserve":
            held[row["id"]] = row["usd"]
        elif row["event"] == "settle":
            held.pop(row["id"], None)
            spend = stages[row["id"].split("|")[0]]
            spend.settled_usd += row["usd"]
            spend.settled_calls += row["usage"].get("requests", 1)
    for reservation, usd in held.items():
        stages[reservation.split("|")[0]].held_usd += usd
    return dict(stages)


def _calls(estimate: CellCostEstimate, stage: AuditStage) -> int:
    return sum(count for role, count in estimate.calls.items()
               if _STAGE_OF_ROLE[HelperRole(role)] is stage)


def stage_plans(settings: GridSettings) -> dict[tuple[AuditCell, AuditStage], StagePlan]:
    plans = {}
    for cell, estimate in cell_estimates(settings).items():
        dollars = _stage_dollars(estimate, settings.targets[cell.target_key].sizes)
        for stage in AuditStage:
            plans[cell, stage] = StagePlan(_calls(estimate, stage), dollars.get(stage, 0.0))
    return plans


def spend_figure(spend: StageSpend, plan: StagePlan, limits: WatchLimits) -> WatchFigure:
    """The dollars spent, or what the price per call makes of the whole stage when that is more."""
    projected = spend.settled_usd
    if spend.settled_calls >= limits.min_calls_for_a_share:
        projected = max(projected, spend.settled_usd / spend.settled_calls * plan.calls)
    allowed = max(plan.usd * limits.max_spend_over_estimate, plan.usd + limits.min_excess_usd)
    held = f", ${spend.held_usd:.4f} held" if spend.held_usd else ""
    return WatchFigure("projected spend", projected,
                       f"${projected:.4f} (${spend.settled_usd:.4f} settled{held}, "
                       f"estimated ${plan.usd:.4f})", allowed, f"${allowed:.4f}")


def run_spend_figure(stages: dict[str, StageSpend], settings: GridSettings,
                     limits: WatchLimits) -> WatchFigure:
    """Settled and held dollars of the whole ledger, as the run's cap counts them."""
    usd = sum(spend.settled_usd + spend.held_usd for spend in stages.values())
    if settings.run_cap_usd is None:
        return WatchFigure("run spend", usd, f"${usd:.2f}, and the settings hold no run cap", -1.0,
                           "a run cap")
    allowed = limits.max_run_cap_share * settings.run_cap_usd
    return WatchFigure("run spend", usd, f"${usd:.2f} of the ${settings.run_cap_usd:.2f} cap",
                       allowed, f"${allowed:.2f}")
