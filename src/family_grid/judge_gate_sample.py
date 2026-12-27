"""The stored replies and questions a judge gate asks about, and their second question order."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from itertools import count
from pathlib import Path

from src.common.file_io import load_json
from src.common.random_seed import seed_from_label
from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.gpu_work_order_files import read_order_answer
from src.score.batch_judge_fill import screen_responses
from src.score.judge_prompts import MAX_AXES_PER_CALL, paired_axis_order

__all__ = ["draw_gate_replies", "read_gate_audit", "with_every_key_changed"]

_MAX_ORDERS_TRIED = 100_000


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


def _key_numbers(axes: list[dict], prompt_id: str, s: int) -> dict[str, int]:
    """The place of each question in its call, which is the key the judge sees."""
    order = paired_axis_order(axes, f"{prompt_id}|{s}")
    return {axis["axis_id"]: n % MAX_AXES_PER_CALL for n, axis in enumerate(order)}


def with_every_key_changed(rows: Sequence[dict], questions: Sequence[ScoringQuestion]
                           ) -> list[dict]:
    """The rows under new prompt ids, so that no question keeps its key on any reply.

    The judge's stage shuffles the questions by the prompt id, which the judge never
    sees. The first new id that moves every question to another key is taken.
    """
    axes = [question.as_axis() for question in questions]
    changed = []
    for row in rows:
        before = _key_numbers(axes, row["prompt_id"], row["s"])
        for n in count(1):
            if n > _MAX_ORDERS_TRIED:
                raise ValueError(f"no order gives all {len(axes)} questions another key")
            prompt_id = f"{row['prompt_id']}#order{n}"
            after = _key_numbers(axes, prompt_id, row["s"])
            if all(after[axis_id] != key for axis_id, key in before.items()):
                break
        changed.append({**row, "prompt_id": prompt_id})
    return changed
