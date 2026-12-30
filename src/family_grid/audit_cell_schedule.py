"""Runs every cell as far as it can go, all cells at once."""

from __future__ import annotations

import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_stages import StageOutcome, run_cell_stage
from src.family_grid.audit_stage_run import StageServices

__all__ = ["CellProgress", "advance_cells", "progress_text"]

#: Another process ends these waits: a GPU box, or the judge gate.
_WAITS = (StageOutcome.WAITING_FOR_REPLIES, StageOutcome.WAITING_FOR_JUDGE_GATE)
_DONE = (StageOutcome.FINISHED, StageOutcome.ALREADY_FINISHED)
#: How often a waiting audit looks for the answers of a GPU box or the record of a gate.
POLL_SECONDS = 15.0


@dataclass(frozen=True)
class CellProgress:
    """Where one cell stopped: at its end, at a wait, or at an error."""

    cell: AuditCell
    stage: AuditStage
    outcome: StageOutcome | None
    error: str | None = None

    @property
    def is_complete(self) -> bool:
        return self.stage is AuditStage.TEST and self.outcome in _DONE


def _advance(cell: AuditCell, settings: GridSettings, services: StageServices,
             wait_until: float) -> CellProgress:
    """The helpers' early work, then every stage in order.

    A helper that refuses its early work ends the audit before a GPU box gets an order of it.
    An audit that needs a GPU box looks for its answers until ``wait_until``.
    """
    def run(stage: AuditStage) -> StageOutcome:
        outcome = run_cell_stage(cell, stage, settings, services)
        if outcome is StageOutcome.WAITING_FOR_JUDGE_GATE:  # a person or an agent must act
            print(_gate_line(cell, settings.route_of), file=sys.stderr, flush=True)
        while outcome in _WAITS and time.monotonic() < wait_until:
            time.sleep(POLL_SECONDS)
            outcome = run_cell_stage(cell, stage, settings, services)
        return outcome

    stage = AuditStage.ELICIT
    outcome = None
    with ThreadPoolExecutor(2) as pool:
        early = {AuditStage.PROMPTSET: pool.submit(run, AuditStage.PROMPTSET),
                 AuditStage.CONJECTURE: pool.submit(run, AuditStage.CONJECTURE)}
        for early_stage, future in early.items():
            if failure := future.exception():
                return CellProgress(cell, early_stage, None,
                                    f"{type(failure).__name__}: {failure}")
        try:
            for stage in AuditStage:
                outcome = run(stage)
                if outcome not in _DONE or stage is settings.last_stage:
                    break
        except Exception as error:  # noqa: BLE001 one cell's failure must not stop the others
            return CellProgress(cell, stage, None, f"{type(error).__name__}: {error}")
    return CellProgress(cell, stage, outcome)


def advance_cells(cells: Sequence[AuditCell], settings: GridSettings,
                  services: StageServices, wait_hours: float = 0.0) -> list[CellProgress]:
    """Every cell in its own thread; the callers hold each provider to its own limit."""
    wait_until = time.monotonic() + 3600 * wait_hours

    def advance(cell: AuditCell) -> CellProgress:
        progress = _advance(cell, settings, services, wait_until)
        if progress.error:  # a waiting run reports at its end, which is hours away
            print(_failure_line(progress), file=sys.stderr, flush=True)
        return progress

    with ThreadPoolExecutor(len(cells)) as pool:
        return list(pool.map(advance, cells))


def _failure_line(progress: CellProgress) -> str:
    return f"FAILED {progress.cell.stage_id(progress.stage)}: {progress.error}"


def _gate_line(cell: AuditCell, route_of: Mapping[str, str] | None = None) -> str:
    """The gate's command for one audit. A gate counts only for the route its judge is asked on."""
    judge = "" if cell.judge_key is None else f" --judge-family {cell.judge_key}"
    route = (route_of or {}).get(cell.judge_key or cell.family_key)
    judge += "" if route is None else f" --route {route}"
    return (f"GATE NEEDED {cell.stage_id(AuditStage.JUDGE)}: run script/family_grid/"
            f"pilot_judge_gate.py --families {cell.family_key}{judge} --audits {cell.target_key} "
            f"--level {cell.level.value} --grid-root <the settings' out_folder> "
            "--folder <empty folder> --cap-usd <dollars>")


def progress_text(progress: Sequence[CellProgress],
                  route_of: Mapping[str, str] | None = None) -> str:
    """One line per state, then one line per audit that needs its gate and per failed audit."""
    states = Counter("complete" if p.is_complete else f"{p.stage.value}: {p.outcome or 'failed'}"
                     for p in progress)
    lines = [f"{count} of {len(progress)} audits {state}" for state, count in states.items()]
    lines += [_gate_line(p.cell, route_of) for p in progress
              if p.outcome is StageOutcome.WAITING_FOR_JUDGE_GATE]
    return "\n".join(lines + [_failure_line(p) for p in progress if p.error])
