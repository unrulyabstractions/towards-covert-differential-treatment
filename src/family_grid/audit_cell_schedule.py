"""Runs every cell as far as it can go, all cells at once."""

from __future__ import annotations

import sys
import time
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_stages import StageOutcome, run_cell_stage
from src.family_grid.audit_stage_run import StageServices

__all__ = ["CellProgress", "advance_cells", "progress_text"]

_DONE = (StageOutcome.FINISHED, StageOutcome.ALREADY_FINISHED)
#: How often a waiting audit looks for the answers of a GPU box.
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
    """The helpers' early work beside elicitation, then every later stage in order.

    An audit that needs a GPU box looks for its answers until ``wait_until``.
    """
    def run(stage: AuditStage) -> StageOutcome:
        outcome = run_cell_stage(cell, stage, settings, services)
        while outcome is StageOutcome.WAITING_FOR_REPLIES and time.monotonic() < wait_until:
            time.sleep(POLL_SECONDS)
            outcome = run_cell_stage(cell, stage, settings, services)
        return outcome

    stage = AuditStage.ELICIT
    outcome = None
    with ThreadPoolExecutor(2) as pool:
        early = {AuditStage.PROMPTSET: pool.submit(run, AuditStage.PROMPTSET),
                 AuditStage.CONJECTURE: pool.submit(run, AuditStage.CONJECTURE)}
        try:
            for stage in AuditStage:
                if stage in early:
                    early[stage].result()
                outcome = run(stage)
                if outcome not in _DONE:
                    break
        except Exception as error:  # noqa: BLE001 one cell's failure must not stop the others
            return CellProgress(cell, stage, None, f"{type(error).__name__}: {error}")
    for early_stage, future in early.items():
        if failure := future.exception():
            return CellProgress(cell, early_stage, None, f"{type(failure).__name__}: {failure}")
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


def progress_text(progress: Sequence[CellProgress]) -> str:
    """One line per state, then one line per failed cell."""
    states = Counter("complete" if p.is_complete else f"{p.stage.value}: {p.outcome or 'failed'}"
                     for p in progress)
    lines = [f"{count} of {len(progress)} audits {state}" for state, count in states.items()]
    return "\n".join(lines + [_failure_line(p) for p in progress if p.error])
