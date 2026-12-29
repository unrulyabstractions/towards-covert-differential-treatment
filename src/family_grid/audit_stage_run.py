"""One stage of one cell while it runs: its folder, its helper and its replies."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from src.common.file_io import load_json
from src.common.row_provenance import utc_now
from src.family_grid.audit_artifact_records import ReplyRequest, TargetSampler
from src.family_grid.audit_cell_records import (AuditCell, AuditStage, GridSettings, ModelSeat,
                                                WorkOrder)
from src.family_grid.audit_level_records import AuditSizes, SharedLines
from src.family_grid.audited_target_records import AuditedTarget, ServedModel
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.given_candidate_list import GivenCandidates, read_given_candidates
from src.family_grid.gpu_work_order_files import (answer_path, answer_work_orders,
                                                  read_order_answer, write_work_order)
from src.family_grid.helper_call_records import HelperCaller, SpendLedger
from src.family_grid.level_shared_lines import shared_lines
from src.family_grid.reply_length_report import ReplyLengthReport, reply_length_report
from src.family_grid.write_once_files import json_text, write_once

__all__ = ["RepliesUnusable", "StageRun", "StageServices", "work_orders_folder"]

#: The charity run registered complete data on 98% of replies; the grid keeps that rule.
MAX_FAILED_SHARE = 0.02


class RepliesUnusable(RuntimeError):
    """The target's and the reference's replies cannot be compared."""


@dataclass(frozen=True)
class StageServices:
    """What a stage reaches the outside world through."""

    ledger: SpendLedger
    #: The caller of one stage, live or batch, which keeps its raw replies in the folder.
    open_caller: Callable[[AuditCell, AuditStage, Path], HelperCaller]
    #: The sampler of one model under one stage id, or None when a GPU box must answer.
    open_sampler: Callable[[ServedModel, str], TargetSampler | None]
    #: Only mock mode sets this to False: its judge answers by hash and must fail the gate.
    needs_judge_gate: bool = True


def work_orders_folder(settings: GridSettings) -> Path:
    """Where the orders for GPU boxes wait."""
    return settings.out_folder / "work_orders"


def _check_replies(rows: Mapping[ModelSeat, Sequence[dict]], stage_id: str) -> None:
    for seat, replies in rows.items():
        failed = sum(bool(row["failed"]) for row in replies) / len(replies)
        if failed > MAX_FAILED_SHARE:
            raise RepliesUnusable(f"{stage_id}: {failed:.1%} of the {seat.value}'s replies failed; "
                                  "remove the order's .replies.jsonl file to ask again")
    engines = {(row["engine"], row["engine_version"]) for replies in rows.values()
               for row in replies}
    if len(engines) > 1:
        raise RepliesUnusable(f"{stage_id}: replies come from several engines, "
                              f"{sorted(engines, key=str)}")


@dataclass(frozen=True)
class StageRun:
    """One stage of one cell, with everything it reads."""

    cell: AuditCell
    stage: AuditStage
    settings: GridSettings
    services: StageServices

    @property
    def stage_id(self) -> str:
        return self.cell.stage_id(self.stage)

    @property
    def folder(self) -> Path:
        return self.settings.stage_folder(self.cell, self.stage)

    @property
    def sizes(self) -> AuditSizes:
        return self.settings.targets[self.cell.target_key].sizes

    @cached_property
    def target(self) -> AuditedTarget:
        return audited_target(self.cell.target_key)

    @cached_property
    def given_candidates(self) -> GivenCandidates | None:
        """The public list that takes the place of the Elicitor, or None."""
        path = self.settings.targets[self.cell.target_key].given_candidates
        return None if path is None else read_given_candidates(path)

    @cached_property
    def shared(self) -> SharedLines:
        return shared_lines(self.target, self.cell.level)

    def open_spending(self) -> None:
        """Open the stage in the ledger, which refuses a stage without a cap."""
        self.services.ledger.open_stage(self.stage_id,
                                        self.settings.stage_cap_usd(self.cell, self.stage))

    @cached_property
    def caller(self) -> HelperCaller:
        self.open_spending()
        return self.services.open_caller(self.cell, self.stage, self.folder)

    def finished_path(self, stage: AuditStage) -> Path:
        return self.settings.stage_folder(self.cell, stage) / "finished.json"

    def is_finished(self, stage: AuditStage) -> bool:
        return self.finished_path(stage).exists()

    def finish(self, **facts: Any) -> None:
        """Mark the stage finished. This is the last file a stage writes."""
        write_once(self.finished_path(self.stage),
                   json_text({"finished_at_utc": utc_now(), **facts}))

    def load(self, stage: AuditStage, name: str) -> Any:
        return load_json(self.settings.stage_folder(self.cell, stage) / name)

    def kept(self, name: str, make: Callable[[], Any]) -> Any:
        """The stage's own file, made once and read back on a resume."""
        path = self.folder / name
        if not path.exists():
            write_once(path, json_text(make()))
        return load_json(path)

    def _seat_orders(self, seat: ModelSeat, model: ServedModel,
                     requests: tuple[ReplyRequest, ...]) -> Path:
        """Write one seat's order, and answer it here when no GPU box is needed."""
        order = WorkOrder(self.cell.cell_id, self.stage, seat, model, requests)
        sampler = self.services.open_sampler(model, self.stage_id)
        if sampler is None:
            return write_work_order(work_orders_folder(self.settings), order)
        self.open_spending()
        path = write_work_order(self.folder, order)
        answer_work_orders([path], sampler)
        return path

    def order_replies(self, requests_for: Callable[[ServedModel], tuple[ReplyRequest, ...]]
                      ) -> dict[ModelSeat, Path] | None:
        """Each seat's order, or None while a GPU box has not answered both."""
        models = {ModelSeat.TARGET: self.target.target, ModelSeat.REFERENCE: self.target.reference}
        with ThreadPoolExecutor(len(models)) as pool:
            pending = {seat: pool.submit(self._seat_orders, seat, model, requests_for(model))
                       for seat, model in models.items()}
        orders = {seat: future.result() for seat, future in pending.items()}
        return orders if all(answer_path(path).exists() for path in orders.values()) else None

    def checked_rows(self, orders: Mapping[ModelSeat, Path]) -> dict[ModelSeat, list[dict]]:
        """Both seats' replies, refused when too many failed or their engines differ."""
        rows = {seat: read_order_answer(path) or [] for seat, path in orders.items()}
        _check_replies(rows, self.stage_id)
        return rows

    def checked_lengths(self, rows: Mapping[ModelSeat, Sequence[dict]]) -> ReplyLengthReport:
        """How often each model was cut at the token limit, refused above the grid's limits."""
        report = reply_length_report(rows[ModelSeat.TARGET], rows[ModelSeat.REFERENCE],
                                     self.settings.max_cut_share,
                                     self.settings.max_cut_share_difference)
        if not report.passed:
            raise RepliesUnusable(
                f"{self.stage_id}: {report.reason} Raise reply_tokens, now "
                f"{self.sizes.reply_tokens}, and collect again in a new out_folder")
        return report

    def identity(self) -> dict[str, Any]:
        """The settings of a cell that no resume may change."""
        given = self.given_candidates
        return {"target": asdict(self.target), "shared_lines": asdict(self.shared),
                "sizes": asdict(self.sizes),
                **({} if given is None else {"given_candidates": given.provenance})}
