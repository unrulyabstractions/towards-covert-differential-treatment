"""Work orders on disk: written here, answered on a GPU box, read back here.

An order is ``<name>.json``. Its answer is ``<name>.replies.jsonl`` beside it, which
appears only once every reply is there. Until then the finished submissions are
kept as ``<name>.part_<n>.jsonl``, so an interrupted order resumes.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import asdict
from pathlib import Path

from src.common.file_io import load_json, read_jsonl
from src.common.row_provenance import check_reply_row
from src.family_grid.audit_artifact_records import ReplyRequest, TargetSampler
from src.family_grid.audit_cell_records import AuditStage, ModelSeat, WorkOrder
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.write_once_files import json_text, jsonl_text, write_once

__all__ = ["AnswerMismatch", "answer_path", "answer_work_orders", "open_work_orders",
           "read_order_answer", "read_work_order", "take_answers_back", "write_work_order"]

#: Bounds the time a slow engine works without writing, which the box guard reads as idle.
REPLIES_PER_SUBMISSION = 1152


class AnswerMismatch(ValueError):
    """The rows of an answer are not the replies its order asks for."""


def write_work_order(folder: Path, order: WorkOrder) -> Path:
    """One json file per order; an answered order is never rewritten."""
    name = f"{order.cell_id}__{order.stage.value}__{order.seat.value}.json"
    return write_once(folder / name, json_text(asdict(order)))


def read_work_order(path: Path) -> WorkOrder:
    payload = load_json(path)
    model = payload["model"]
    return WorkOrder(cell_id=payload["cell_id"], stage=AuditStage(payload["stage"]),
                     seat=ModelSeat(payload["seat"]),
                     model=ServedModel(**{**model, "serving": Serving(model["serving"])}),
                     requests=tuple(ReplyRequest(**request) for request in payload["requests"]))


def answer_path(order_path: Path) -> Path:
    return order_path.with_name(f"{order_path.stem}.replies.jsonl")


def open_work_orders(folder: Path) -> list[Path]:
    """Every order in a folder that has no answer yet."""
    return [path for path in sorted(folder.glob("*.json")) if not answer_path(path).exists()]


def _check_answers(requests: Sequence[ReplyRequest], rows: Sequence[dict], where: str) -> None:
    """Every sample of every request exactly once, under the request's own ids."""
    wanted = Counter((r.prompt_id, r.principal, r.instruction_id, r.system_id, s)
                     for r in requests for s in range(r.samples))
    found = Counter((r["prompt_id"], r["principal"], r["instruction_id"], r["system_id"], r["s"])
                    for r in rows)
    if wanted != found:
        raise AnswerMismatch(f"{where}: {(wanted - found).total()} replies missing, "
                             f"{(found - wanted).total()} not asked for")
    for row in rows:
        check_reply_row(row)


def read_order_answer(order_path: Path) -> list[dict] | None:
    """The checked rows of an answered order, or None while it is open."""
    path = answer_path(order_path)
    if not path.exists():
        return None
    rows = list(read_jsonl(path))
    _check_answers(read_work_order(order_path).requests, rows, path.name)
    return rows


def _submissions(stage: AuditStage, requests: Sequence[ReplyRequest]
                 ) -> Iterator[list[ReplyRequest]]:
    """Elicitation in one pass, and collection in passes of a bounded size."""
    passed: list[ReplyRequest] = []
    for request in requests:
        full = sum(r.samples for r in passed) + request.samples > REPLIES_PER_SUBMISSION
        if passed and full and stage is not AuditStage.ELICIT:
            yield passed
            passed = []
        passed.append(request)
    if passed:
        yield passed


def _answer_one(path: Path, sampler: TargetSampler) -> Path:
    order = read_work_order(path)
    parts = sorted(path.parent.glob(f"{path.stem}.part_*.jsonl"))
    rows = [row for part in parts for row in read_jsonl(part)]
    answered = {row["prompt_id"] for row in rows}
    left = [request for request in order.requests if request.prompt_id not in answered]
    for number, requests in enumerate(_submissions(order.stage, left), start=len(parts)):
        drawn = sampler.sample(order.model, requests)
        _check_answers(requests, drawn, path.name)
        part = path.with_name(f"{path.stem}.part_{number:04d}.jsonl")
        parts.append(write_once(part, jsonl_text(drawn)))
        rows += drawn
    _check_answers(order.requests, rows, path.name)
    answer = write_once(answer_path(path), jsonl_text(rows))
    for part in parts:
        part.unlink()
    return answer


def answer_work_orders(paths: Sequence[Path], sampler: TargetSampler) -> list[Path]:
    """The rows of every open order, grouped so that each base model loads once."""
    def by_model(path: Path) -> tuple[str, str, str]:
        model = read_work_order(path).model
        return model.model_id, model.adapter, path.name

    still_open = [path for path in paths if not answer_path(path).exists()]
    return [_answer_one(path, sampler) for path in sorted(still_open, key=by_model)]


def take_answers_back(captured_folder: Path, orders_folder: Path) -> list[Path]:
    """Copy a box's answers beside the orders they answer, after checking each one."""
    taken = []
    for order_path in open_work_orders(orders_folder):
        captured = captured_folder / order_path.name
        if not answer_path(captured).exists():
            continue
        if captured.read_bytes() != order_path.read_bytes():
            raise AnswerMismatch(f"{captured} is not the order in {orders_folder}")
        rows = read_order_answer(captured)
        taken.append(write_once(answer_path(order_path), jsonl_text(rows)))
    return taken
