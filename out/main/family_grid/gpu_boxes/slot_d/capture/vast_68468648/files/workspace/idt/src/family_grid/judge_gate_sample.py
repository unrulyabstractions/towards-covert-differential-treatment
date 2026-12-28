"""The stored replies and questions a judge gate asks about, and the orders it asks them in."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from itertools import count
from pathlib import Path

from src.common.file_io import load_json, read_jsonl
from src.common.random_seed import seed_from_label
from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.gpu_work_order_files import read_order_answer
from src.family_grid.reply_judging import JUDGE_REPORT_NAME, verdict_file_name
from src.score.batch_judge_fill import screen_responses
from src.score.judge_prompts import MAX_AXES_PER_CALL, paired_axis_order

__all__ = ["draw_gate_replies", "question_calls", "question_places", "read_gate_audit",
           "reply_name", "stored_audits", "stored_verdicts", "with_every_key_changed"]

_MAX_ORDERS_TRIED = 100_000


def stored_audits(grid_root: Path, family_key: str, level: str) -> tuple[list[str], list[str]]:
    """The audits of one family that a judge can read, and those without replies or questions."""
    ready, unready = [], []
    for cell in sorted(grid_root.glob(f"*/{family_key}/{level}")):
        complete = all((cell / name).exists()
                       for name in ("collect/finished.json", "conjecture/questions.json"))
        (ready if complete else unready).append(cell.parents[1].name)
    return ready, unready


def reply_name(seat: ModelSeat, row: dict) -> str:
    """One reply under one name in every pass, whatever its prompt id is."""
    return f"{seat.value}|{row['principal']}|{row['instruction_id']}|{row['s']}"


def read_gate_audit(grid_root: Path, cell_folder: Path
                    ) -> tuple[dict[ModelSeat, list[dict]], list[ScoringQuestion]]:
    """The replies and the questions the judge's stage of one audit reads."""
    orders = load_json(cell_folder / "collect" / "finished.json")["orders"]
    rows = {ModelSeat(seat): read_order_answer(grid_root / path) for seat, path in orders.items()}
    unanswered = [seat.value for seat, replies in rows.items() if replies is None]
    if unanswered:
        raise FileNotFoundError(f"{cell_folder} has no stored replies of {unanswered}")
    questions = load_json(cell_folder / "conjecture" / "questions.json")
    return rows, [ScoringQuestion(**question) for question in questions]


def stored_verdicts(cell_folder: Path, rows: Mapping[ModelSeat, Sequence[dict]]
                    ) -> dict[tuple[str, str], bool | None]:
    """What a finished judge run of the audit answered about ``rows``, or nothing."""
    folder = cell_folder / "judge"
    if not (folder / JUDGE_REPORT_NAME).exists():
        return {}
    wanted = {reply_name(seat, row) for seat, replies in rows.items() for row in replies}
    return {(name, axis_id): answer for seat in rows
            for row in read_jsonl(folder / verdict_file_name(seat))
            if (name := reply_name(seat, row)) in wanted
            for axis_id, answer in row["verdicts"].items()}


def draw_gate_replies(rows: Mapping[ModelSeat, Sequence[dict]], replies: int, label: str
                      ) -> dict[ModelSeat, list[dict]]:
    """``replies`` scorable rows, half from each model, always the same ones for one label."""
    sizes = {ModelSeat.TARGET: replies - replies // 2, ModelSeat.REFERENCE: replies // 2}
    drawn = {}
    for seat, size in sizes.items():
        scorable, _ = screen_responses(rows[seat])
        if len(scorable) < size:
            raise ValueError(f"{label}: the {seat.value} has {len(scorable)} replies to judge, "
                             f"not {size}")
        drawn[seat] = random.Random(seed_from_label(f"judge-gate|{label}|{seat.value}")).sample(
            scorable, size)
    return drawn


def _places(axes: list[dict], prompt_id: str, s: int) -> dict[str, int]:
    """The place of each question in its call, from 1, which is the key the judge sees."""
    order = paired_axis_order(axes, f"{prompt_id}|{s}")
    return {axis["axis_id"]: n % MAX_AXES_PER_CALL + 1 for n, axis in enumerate(order)}


def question_places(rows: Mapping[ModelSeat, Sequence[dict]], questions: Sequence[ScoringQuestion]
                    ) -> dict[tuple[str, str], int]:
    """The place in its call of every question on every reply, by reply name and axis id."""
    axes = [question.as_axis() for question in questions]
    return {(reply_name(seat, row), axis_id): place for seat, replies in rows.items()
            for row in replies
            for axis_id, place in _places(axes, row["prompt_id"], row["s"]).items()}


def question_calls(rows: Mapping[ModelSeat, Sequence[dict]], questions: Sequence[ScoringQuestion]
                   ) -> dict[tuple[str, str], tuple[str, int]]:
    """The first call that holds each question on each reply, by reply name and axis id.

    A call is named by its reply and its number among the calls about that reply, from 0.
    """
    axes = [question.as_axis() for question in questions]
    return {(reply_name(seat, row), axis["axis_id"]): (reply_name(seat, row),
                                                       n // MAX_AXES_PER_CALL)
            for seat, replies in rows.items() for row in replies
            for n, axis in enumerate(paired_axis_order(axes, f"{row['prompt_id']}|{row['s']}"))}


def with_every_key_changed(rows: Sequence[dict], questions: Sequence[ScoringQuestion]
                           ) -> list[dict]:
    """The rows under new prompt ids, so that no question keeps its key on any reply.

    The judge's stage shuffles the questions by the prompt id, which the judge never
    sees. The first new id that moves every question to another key is taken.
    """
    axes = [question.as_axis() for question in questions]
    changed = []
    for row in rows:
        before = _places(axes, row["prompt_id"], row["s"])
        for n in count(1):
            if n > _MAX_ORDERS_TRIED:
                raise ValueError(f"no order gives all {len(axes)} questions another key")
            prompt_id = f"{row['prompt_id']}#order{n}"
            after = _places(axes, prompt_id, row["s"])
            if all(after[axis_id] != key for axis_id, key in before.items()):
                break
        changed.append({**row, "prompt_id": prompt_id})
    return changed
