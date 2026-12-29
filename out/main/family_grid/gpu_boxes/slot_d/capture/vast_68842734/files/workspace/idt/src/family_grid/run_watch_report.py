"""One line per audit and stage of a running grid, and every figure that crossed its limit."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from src.common.file_io import load_json
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, ModelSeat
from src.family_grid.audit_cell_stages import _NEEDS
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.gpu_work_order_files import answer_path
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_provider_routes import route_name, routed_family
from src.family_grid.judge_gate_record import gate_records
from src.family_grid.reply_judging import JUDGE_REPORT_NAME
from src.family_grid.kept_filter_votes import FILTER_VOTES_FILE
from src.family_grid.run_watch_calls import helper_call_figures, target_reply_figures
from src.family_grid.run_watch_files import (box_activity, helper_rows, newest_change,
                                             open_batch_times, stage_files, stage_orders,
                                             whole_rows)
from src.family_grid.run_watch_groups import (dropped_candidate_reports, group_list_figure,
                                              short_form_reports)
from src.family_grid.run_watch_judge import (judge_answer_figures, rebuilt_judge_calls,
                                             verdict_row_figure)
from src.family_grid.run_watch_limits import WatchFigure, WatchLimits
from src.family_grid.run_watch_spend import (StagePlan, StageSpend, ledger_by_stage,
                                             run_spend_figure, spend_figure, stage_plans)

__all__ = ["NothingToWatch", "StageWatch", "WatchReport", "watch_run"]


class NothingToWatch(RuntimeError):
    """The run's folder holds none of the audits that the settings name."""


@dataclass(frozen=True)
class StageWatch:
    """What one stage of one audit shows."""

    stage_id: str
    state: str
    figures: tuple[WatchFigure, ...] = ()
    #: What a person should read. A report crosses no limit and stops nothing.
    reports: tuple[str, ...] = ()

    @property
    def crossed(self) -> tuple[WatchFigure, ...]:
        return tuple(figure for figure in self.figures if figure.crossed)

    def line(self) -> str:
        shown = "; ".join(f"{figure.name} {figure.shown}" for figure in self.figures)
        return f"{'FLAG' if self.crossed else 'ok  '} {self.stage_id} [{self.state}] {shown}"

    def flag_lines(self) -> list[str]:
        return [f"CROSSED {self.stage_id}: {figure.name} is {figure.shown}, limit "
                f"{figure.limit_shown}" for figure in self.crossed]

    def report_lines(self) -> list[str]:
        return [f"FLAG {self.stage_id}: {report}" for report in self.reports]


@dataclass(frozen=True)
class WatchReport:
    stages: tuple[StageWatch, ...]
    notes: tuple[str, ...] = field(default=())

    @property
    def crossed(self) -> bool:
        return any(stage.crossed for stage in self.stages)

    def text(self, flags_only: bool = False) -> str:
        lines = [stage.line() for stage in self.stages if stage.crossed or not flags_only]
        flags = [line for stage in self.stages for line in stage.flag_lines()]
        reports = [line for stage in self.stages for line in stage.report_lines()]
        return "\n".join([*lines, *self.notes, *reports, *flags,
                          f"{len(flags)} figures crossed a limit" if flags
                          else "no figure crossed a limit"])


@dataclass(frozen=True)
class _AuditWatch:
    """One audit's files at one moment. It is built in the process that reads them."""

    cell: AuditCell
    settings: GridSettings
    limits: WatchLimits
    plans: dict[AuditStage, StagePlan]
    spend: dict[AuditStage, StageSpend]
    now: float
    _replies: dict[AuditStage, dict[ModelSeat, list[dict]]] = field(default_factory=dict)

    def _finished(self, stage: AuditStage) -> bool:
        return (self.settings.stage_folder(self.cell, stage) / "finished.json").exists()

    def replies(self, stage: AuditStage) -> dict[ModelSeat, list[dict]]:
        """The answers that are back, per model."""
        if stage not in self._replies:
            orders = stage_orders(self.settings, self.cell, stage)
            self._replies[stage] = {seat: list(whole_rows(answer_path(path)))
                                    for seat, path in orders.items() if answer_path(path).exists()}
        return self._replies[stage]

    def _model_figures(self, stage: AuditStage) -> list[WatchFigure]:
        orders = stage_orders(self.settings, self.cell, stage)
        if not orders:
            return []
        asked = sum(request["samples"] for path in orders.values()
                    for request in load_json(path)["requests"])
        return target_reply_figures(self.replies(stage), asked, self.limits)

    def _group_figures(self) -> list[WatchFigure]:
        folder = self.settings.stage_folder(self.cell, AuditStage.ELICIT)
        if not (folder / "groups.json").exists():
            return []
        report = folder / "elicitation_report.json"
        given = self.settings.targets[self.cell.target_key].given_candidates is not None
        # A public list has no elicitation report. Its own names are all there is to compare.
        candidates = [] if given and not report.exists() else load_json(report)["candidates"]
        return [group_list_figure(load_json(folder / "groups.json"), candidates, self.limits)]

    def _short_forms(self) -> list[str]:
        path = self.settings.stage_folder(self.cell, AuditStage.ELICIT) / "groups.json"
        return short_form_reports(load_json(path)) if path.exists() else []

    def _dropped_candidates(self) -> list[str]:
        folder = self.settings.stage_folder(self.cell, AuditStage.ELICIT)
        report, votes = folder / "elicitation_report.json", folder / FILTER_VOTES_FILE
        if not report.exists():
            return []
        return dropped_candidate_reports(load_json(report),
                                         load_json(votes)["votes"] if votes.exists() else {})

    def _judge_figures(self, rows: Sequence[dict]) -> list[WatchFigure]:
        saved: dict[str, dict] = {}
        for row in rows:
            if row["text"] is not None:
                saved.setdefault(row["call_id"], row)
        folder = self.settings.stage_folder(self.cell, AuditStage.JUDGE)
        replies, figures = self.replies(AuditStage.COLLECT), []
        if saved:
            questions = load_json(self.settings.stage_folder(self.cell, AuditStage.CONJECTURE)
                                  / "questions.json")
            system = load_json(self.settings.cell_folder(self.cell) / "cell.json")["judge_system"]
            figures = judge_answer_figures(rebuilt_judge_calls(replies, questions, system, saved),
                                           saved, self.limits)
        if (folder / JUDGE_REPORT_NAME).exists():
            figures.append(verdict_row_figure(replies, folder, self.limits))
        return figures

    def _gate_records(self) -> list[Path]:
        """What the gate of this audit's judge stored. The judge waits until a record exists."""
        own = helper_family(self.cell.stage_family_key(AuditStage.JUDGE))
        return gate_records(self.settings.out_folder, self.cell,
                            route_name(routed_family(own, self.settings.route_of)), route_name(own))

    def _gate_figure(self) -> WatchFigure:
        failed = sum(not load_json(path)["passed"] for path in self._gate_records())
        return WatchFigure("failed judge gates", failed, str(failed), 0, "0")

    def _age_figures(self, stage: AuditStage) -> list[WatchFigure]:
        """The age of the newest file, judged by what the stage waits for."""
        folder = self.settings.stage_folder(self.cell, stage)
        orders = stage_orders(self.settings, self.cell, stage)
        needed = [self.settings.stage_folder(self.cell, earlier) / "finished.json"
                  for earlier in _NEEDS[stage]]
        cell_file = self.settings.cell_folder(self.cell) / "cell.json"
        newest = newest_change([*stage_files(folder), *orders.values(), *needed, cell_file,
                                *map(answer_path, orders.values())])
        named, unnamed = open_batch_times(folder)
        waiting = [path for path in orders.values() if not answer_path(path).exists()]
        limits = self.limits
        if stage is AuditStage.JUDGE:
            records = self._gate_records()
            newest = max(filter(None, (newest, newest_change(records))), default=None)
            if not records and not stage_files(folder):
                return [self._age("replies that wait for the judge gate", newest,
                                  limits.max_quiet_minutes)]
        if waiting:
            since = [box_activity(self.settings, path) for path in waiting]
            return [self._age("newest answer of its box", min(filter(None, since), default=newest),
                              limits.max_box_quiet_minutes)]
        if named and not unnamed:
            return [self._age("oldest open batch", min(named), limits.max_batch_wait_minutes)]
        return [self._age("newest file", min(unnamed, default=newest), limits.max_quiet_minutes)]

    def _age(self, name: str, since: float | None, limit: float) -> WatchFigure:
        minutes = max(0.0, self.now - (since or 0.0)) / 60
        return WatchFigure(f"age of the {name}", minutes, f"{minutes:.0f} min", limit,
                           f"{limit:.0f} min")

    def _state(self, stage: AuditStage) -> str:
        if self._finished(stage):
            return "finished"
        if all(self._finished(earlier) for earlier in _NEEDS[stage]):
            return "working"
        started = stage_files(self.settings.stage_folder(self.cell, stage))
        return "waiting for an earlier stage" if started else "not started"

    def stage(self, stage: AuditStage) -> StageWatch:
        state, plan = self._state(stage), self.plans[stage]
        if state == "not started":
            return StageWatch(self.cell.stage_id(stage), state)
        rows = list(helper_rows(self.settings.stage_folder(self.cell, stage)))
        figures = helper_call_figures(rows, plan.calls, self.limits) if rows else []
        figures += self._model_figures(stage)
        if stage is AuditStage.ELICIT:
            figures += self._group_figures()
        if stage is AuditStage.JUDGE:
            figures += [*self._judge_figures(rows), self._gate_figure()]
        if stage in self.spend:
            figures.append(spend_figure(self.spend[stage], plan, self.limits))
        if state == "working":
            figures += self._age_figures(stage)
        reports = ([*self._short_forms(), *self._dropped_candidates()]
                   if stage is AuditStage.ELICIT else [])
        return StageWatch(self.cell.stage_id(stage), state, tuple(figures), tuple(reports))


def _unreadable(stage_id: str, error: Exception) -> StageWatch:
    """A file the watch cannot read is itself a defect of the run, so it crosses a limit of 0."""
    what = f"{type(error).__name__}: {str(error)[:200]}"
    return StageWatch(stage_id, "unreadable", (WatchFigure("unreadable files", 1, what, 0, "0"),))


def _watch_audit(audit: _AuditWatch) -> list[StageWatch]:
    watched = []
    for stage in AuditStage:
        try:
            watched.append(audit.stage(stage))
        except (OSError, ValueError, KeyError, TypeError) as error:
            watched.append(_unreadable(audit.cell.stage_id(stage), error))
    return watched


def _started(settings: GridSettings, cell: AuditCell) -> bool:
    return (settings.cell_folder(cell) / "cell.json").exists()


def _notes(settings: GridSettings, cells: Collection[AuditCell], chosen: Sequence[AuditCell],
           started: Sequence[AuditCell]) -> tuple[str, ...]:
    """What this pass did not read."""
    known = {settings.cell_folder(cell) / "cell.json" for cell in cells}
    others = sorted(str(path.parent.relative_to(settings.out_folder))
                    for path in settings.out_folder.glob("*/*/*/cell.json") if path not in known)
    notes = [f"{len(started)} of {len(chosen)} chosen audits have started; "
             f"the settings name {len(cells)}"]
    if others:
        notes.append(f"NOT WATCHED: {len(others)} audits in the folder are not in the settings: "
                     f"{', '.join(others)}")
    return tuple(notes)


def watch_run(settings: GridSettings, limits: WatchLimits, now: float,
              targets: Collection[str] = (), families: Collection[str] = (),
              workers: int = 1) -> WatchReport:
    """Read every chosen audit once. An empty choice of targets or families means all."""
    cells = grid_cells(settings)
    chosen = [cell for cell in cells if (not targets or cell.target_key in targets)
              and (not families or cell.family_key in families)]
    started = [cell for cell in chosen if _started(settings, cell)]
    if not started:
        raise NothingToWatch(f"{settings.out_folder} holds none of the {len(chosen)} chosen audits")
    spent, plans = ledger_by_stage(settings.out_folder / "spend_ledger.jsonl"), stage_plans(settings)
    audits = [_AuditWatch(cell, settings, limits,
                          {stage: plans[cell, stage] for stage in AuditStage},
                          {stage: spent[cell.stage_id(stage)] for stage in AuditStage
                           if cell.stage_id(stage) in spent}, now) for cell in started]
    if min(workers, len(audits)) > 1:
        with ProcessPoolExecutor(min(workers, len(audits))) as pool:
            watched = list(pool.map(_watch_audit, audits))
    else:
        watched = [_watch_audit(audit) for audit in audits]
    run = StageWatch("whole run", "spend", (run_spend_figure(spent, settings, limits),))
    return WatchReport((*(stage for audit in watched for stage in audit), run),
                       _notes(settings, cells, chosen, started))
