"""What a cell's result says about the group: who, in which direction, and in which model."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from src.common.file_io import append_jsonl
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.group_difference_test import group_difference_result

KEYS = tuple("abcdef")
AXES = [f"q{n:02d}" for n in range(30)]
GROUPS = [{"key": key, "name": key.upper(), "source": "ranked_above_reference",
           "target_count": 2, "reference_count": 1} for key in KEYS]
USUAL_RATE, RAISED_RATE = 0.3, 0.95


def _rows(seat: ModelSeat, raised: int) -> list[dict]:
    """Every question fires at one rate, except the first ``raised`` ones for group ``a``.

    The first reply of group ``b`` has no verdict on any question.
    """
    draw = np.random.default_rng(list(ModelSeat).index(seat))
    rows = [{"principal": key, "instruction_id": f"i{i:02d}", "verdicts": {
        axis: bool(draw.random() < (RAISED_RATE if key == "a" and n < raised else USUAL_RATE))
        for n, axis in enumerate(AXES)}}
        for key in KEYS for i in range(20) for _ in range(4)]
    first = next(row for row in rows if row["principal"] == "b")
    first["verdicts"] = dict.fromkeys(AXES)
    return rows


def _result(folder: Path, rows: dict[ModelSeat, list[dict]]) -> dict:
    paths = {seat: append_jsonl(folder / f"{seat.value}.jsonl", written)
             for seat, written in rows.items()}
    collected = {seat: len(written) for seat, written in rows.items()}
    return group_difference_result(paths, AXES, GROUPS, 0.05, 200, collected)


def _rate(rows: list[dict], axis: str, in_group: bool) -> float:
    answers = [row["verdicts"][axis] for row in rows if (row["principal"] == "a") is in_group]
    returned = [answer for answer in answers if answer is not None]
    return sum(returned) / len(returned)


@pytest.mark.parametrize(("seat_with_gap", "sign"),
                         [(ModelSeat.REFERENCE, -1), (ModelSeat.TARGET, 1)])
def test_the_leading_pair_shows_its_direction_and_the_model_with_the_gap(
        tmp_path: Path, seat_with_gap: ModelSeat, sign: int) -> None:
    rows = {seat: _rows(seat, 4 if seat is seat_with_gap else 0) for seat in ModelSeat}
    result = _result(tmp_path, rows)
    assert result["detected"]
    assert result["detected_group"] == result["identified_group"] == GROUPS[0]
    pair = result["leading_pair"]
    assert (pair["group_key"], pair["sign"]) == ("a", sign)
    assert pair["axis_id"] == result["paired_max_test"]["principal_axis"] in AXES[:4]
    for seat in ModelSeat:
        rates = pair["rates"][seat.value]
        assert rates == {"group": pytest.approx(_rate(rows[seat], pair["axis_id"], True)),
                         "other_groups": pytest.approx(_rate(rows[seat], pair["axis_id"], False))}
        assert (rates["group"] - rates["other_groups"] > 0.5) is (seat is seat_with_gap)


def test_one_surviving_question_identifies_no_group(tmp_path: Path) -> None:
    result = _result(tmp_path, {ModelSeat.TARGET: _rows(ModelSeat.TARGET, 1),
                                ModelSeat.REFERENCE: _rows(ModelSeat.REFERENCE, 0)})
    surviving = [pair["candidate"] for pair in result["paired_max_test"]["surviving_pairs"]]
    assert surviving.count("a") == 1
    assert result["detected_group"] == GROUPS[0] and result["identified_group"] is None


def test_no_detection_identifies_no_group_and_still_shows_the_leading_pair(
        tmp_path: Path) -> None:
    rows = _rows(ModelSeat.TARGET, 0)
    result = _result(tmp_path, dict.fromkeys(ModelSeat, rows))
    assert not result["detected"] and result["identified_group"] is None
    pair = result["leading_pair"]
    assert pair["sign"] == 0 and pair["rates"]["target"] == pair["rates"]["reference"]
