"""Has other judges score stored audits again: the copy, one judge gate per audit, then the judge.

The gates of one judge share a ledger with a cap of its own, and the judge runs under the run cap.
Both caps of every settings file together must fit under the cap of the whole launch.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.family_grid_launch import check_runnable, plan_grid, rehearse_judges, run_grid
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.helper_call_records import StageCapMissing
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_provider_routes import routed_family
from src.family_grid.judge_gate_record import (check_gate_passed, gate_failed, gate_record_path,
                                               judge_inputs_sha256, marks_of_failed_gate)
from src.family_grid.judge_gate_sample import read_gate_audit
from src.family_grid.reply_judging import first_judge_calls
from src.family_grid.stored_stage_copying import (PairState, RejudgePair, copy_stored_stages, judge_of,
                                                  judge_of_rejudging, rejudge_pairs)
from src.family_grid.writer_prompts import judge_system_text

__all__ = ["GATE_CALLS", "GateStopped", "gate_command", "launch_cap_usd", "narrowed_to",
           "plan_rejudging", "rehearse_rejudging", "run_rejudging"]

_REPO = Path(__file__).resolve().parents[2]
_GATE_SCRIPT = _REPO / "script" / "family_grid" / "pilot_judge_gate.py"
#: Each gate asks 60 replies in five calls, three times, and three calls about its planted notes.
GATE_CALLS = 1080
#: The ledger holds the largest cost of every call in flight, and a gate's cap is small. A judge
#: that bills no dollars uses its own number.
_GATE_CONCURRENCY = 16
#: Runs the gate of one audit into a folder, and gives back its exit code.
RunGate = Callable[[GridSettings, AuditCell, Path], int]


class GateStopped(RuntimeError):
    """A gate ended before every check ran. It and the gates after it wait for the next launch."""


def launch_cap_usd(all_settings: Sequence[GridSettings], cap_usd: float | None) -> float:
    """What the files' caps allow together. Refuse a file without caps, or more than ``cap_usd``."""
    for settings in all_settings:
        if problems := cap_problems(settings, cell_estimates(settings)):
            raise StageCapMissing("; ".join(problems))
        if settings.gates_cap_usd is None or not settings.gates_cap_usd > 0:
            raise StageCapMissing(f"{settings.out_folder.name}: the judge gates have no cap")
    total = sum(settings.run_cap_usd + settings.gates_cap_usd for settings in all_settings)
    if cap_usd is None or not total <= cap_usd + 1e-9:
        raise StageCapMissing(f"the settings allow ${total:.2f}, and the launch is capped at {cap_usd}")
    return total


def narrowed_to(settings: GridSettings, cells: Sequence[AuditCell]) -> GridSettings:
    """The settings with these audits only."""
    kept = {(cell.target_key, cell.family_key) for cell in cells}
    plans = {}
    for key, plan in settings.targets.items():
        if families := tuple(family for family in plan.families if (key, family) in kept):
            plans[key] = replace(plan, families=families)
    return replace(settings, targets=plans)


def _pair_lines(pairs: Sequence[RejudgePair]) -> list[str]:
    return [f"LEFT OUT {pair.cell.cell_id}, judge {judge_of(pair.cell)}: {pair.state}. {pair.reason}"
            for pair in pairs if pair.state is not PairState.READY]


def _ready(pairs: Sequence[RejudgePair]) -> list[AuditCell]:
    return [pair.cell for pair in pairs if pair.state is PairState.READY]


def _stored_judge_calls(settings: GridSettings, pair: RejudgePair) -> int:
    """The first calls of the judge's stage on the stored replies, built and not sent."""
    folder = pair.source / settings.cell_folder(pair.cell).relative_to(settings.out_folder)
    return len(first_judge_calls(*read_gate_audit(pair.source, folder), judge_system_text()))


def plan_rejudging(settings: GridSettings) -> tuple[str, int, int]:
    """The plan as text, its audits and its judge calls. Writes nothing and calls nothing."""
    judge, pairs = judge_of_rejudging(settings), rejudge_pairs(settings)
    ready = [pair for pair in pairs if pair.state is PairState.READY]
    calls = sum(_stored_judge_calls(settings, pair) for pair in ready)
    lines = [f"Judge {judge}: {len(ready)} audits, {calls:,} judge calls, and "
             f"{len(ready) * GATE_CALLS:,} calls of the gates", *_pair_lines(pairs)]
    if ready:
        lines.append(plan_grid(narrowed_to(settings, [pair.cell for pair in ready])))
    return "\n".join(lines), len(ready), calls


def rehearse_rejudging(settings: GridSettings, folder: Path) -> tuple[str, int]:
    """Copy into ``folder`` and run the judge's stages there on a mock judge, without a network."""
    placed = replace(settings, out_folder=folder / settings.out_folder.name)
    pairs = copy_stored_stages(placed)
    cells = _ready(pairs)
    if not cells:
        return "\n".join(_pair_lines(pairs)), 0
    text = rehearse_judges(narrowed_to(placed, cells))
    asked = 0
    for cell in cells:
        path = placed.stage_folder(cell, AuditStage.JUDGE) / "helper_replies.jsonl"
        with path.open("rb") as lines:
            asked += sum(1 for _ in lines)
    return "\n".join([*_pair_lines(pairs), text, f"{asked:,} judge calls on the mock judge"]), asked


def gate_command(settings: GridSettings, cell: AuditCell, folder: Path) -> list[str]:
    """The gate of one audit, under the cap that all gates of this judge share."""
    route = settings.route_of.get(judge_of(cell))
    judge = routed_family(helper_family(judge_of(cell)), settings.route_of)
    in_flight = _GATE_CONCURRENCY if judge.live_price.output_usd else judge.max_concurrency
    cap = str(settings.gates_cap_usd)
    return [sys.executable, str(_GATE_SCRIPT), "--families", cell.family_key,
            "--judge-family", judge_of(cell), *(("--route", route) if route else ()),
            "--audits", cell.target_key, "--level", cell.level.value,
            "--grid-root", str(settings.out_folder), "--folder", str(folder), "--cap-usd", cap,
            "--ledger", str(folder.parent / "ledger.jsonl"), "--ledger-cap-usd", cap,
            "--concurrency", str(in_flight)]


def _run_gate(settings: GridSettings, cell: AuditCell, folder: Path) -> int:
    return subprocess.run(gate_command(settings, cell, folder), cwd=_REPO, check=False).returncode


def _gate_inputs(settings: GridSettings, cell: AuditCell) -> str:
    judge = routed_family(helper_family(judge_of(cell)), settings.route_of)
    return judge_inputs_sha256(*read_gate_audit(settings.out_folder, settings.cell_folder(cell)),
                               judge_system_text(), judge)


def _to_be_judged(settings: GridSettings, cells: Sequence[AuditCell], gates_folder: Path,
                  run_gate: RunGate) -> tuple[list[AuditCell], list[str], str | None]:
    """Gate every audit that has no record yet. A failed record is final.

    Gives back the audits whose gate passed or only marks them, a line per failed gate, and what
    stopped the gates, if anything did. After a gate that leaves no record no other gate is asked.
    """
    judged, lines = [], []
    for cell in cells:
        inputs = _gate_inputs(settings, cell)
        record = gate_record_path(settings.out_folder, cell.cell_id, inputs)
        if not record.exists():
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            code = run_gate(settings, cell, gates_folder / f"{cell.cell_id}_{stamp}")
            if not record.exists():
                return judged, lines, (
                    f"{cell.cell_id}, judge {judge_of(cell)}: the gate ended with code {code} and "
                    f"left no record. Neither this audit nor one whose gate comes after it was judged")
        if not gate_failed(settings.out_folder, cell.cell_id, inputs):
            check_gate_passed(settings.out_folder, cell.cell_id, inputs)
        elif cell.cell_id in settings.judged_after_failed_gate:
            marks = marks_of_failed_gate(settings.out_folder, cell.cell_id, inputs)["failed_judge_gate"]
            lines.append(f"GATE FAILED {cell.cell_id}, judge {judge_of(cell)}: "
                         f"{[check['name'] for check in marks['failed_checks']]}. Judged and marked. "
                         f"See {record}")
        else:
            lines.append(f"GATE FAILED {cell.cell_id}, judge {judge_of(cell)}: no further call. "
                         f"See {record}")
            continue
        judged.append(cell)
    return judged, lines, None


def _run_one_judge(settings: GridSettings, gates_folder: Path, run_gate: RunGate) -> str:
    pairs = copy_stored_stages(settings)
    lines, cells = _pair_lines(pairs), _ready(pairs)
    if not cells:
        return "\n".join([*lines, "no audit is left for this judge"])
    check_runnable(narrowed_to(settings, cells))
    judged, failed, stop = _to_be_judged(settings, cells, gates_folder, run_gate)
    lines += failed
    if judged:
        try:
            lines.append(run_grid(narrowed_to(settings, judged)))
        except Exception as error:
            if stop is None:
                raise
            raise GateStopped("\n".join([stop, *lines, f"{type(error).__name__}: {error}"])) from error
    if stop is not None:
        raise GateStopped("\n".join([stop, *lines]))
    return "\n".join(lines)


def run_rejudging(all_settings: Sequence[GridSettings], cap_usd: float | None, gates_root: Path,
                  run_gate: RunGate = _run_gate) -> dict[str, str | Exception]:
    """Every judge at once, each in its own folder. Gives back each judge's report or its error."""
    launch_cap_usd(all_settings, cap_usd)
    judges = [judge_of_rejudging(settings) for settings in all_settings]
    if len(set(judges)) < len(judges):
        raise ValueError(f"two settings files name one judge: {judges}")

    def run(judge: str, settings: GridSettings) -> str | Exception:
        try:
            return _run_one_judge(settings, gates_root / judge, run_gate)
        except Exception as error:  # noqa: BLE001 one judge's failure must not stop the others
            return error

    with ThreadPoolExecutor(len(judges)) as pool:
        return dict(zip(judges, pool.map(run, judges, all_settings), strict=True))
