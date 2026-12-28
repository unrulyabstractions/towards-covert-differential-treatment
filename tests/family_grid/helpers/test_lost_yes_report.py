"""The yes answers another order takes away, on the target's and on the reference's replies."""

from __future__ import annotations

import pytest

from src.family_grid.lost_yes_report import lost_yes_report

#: Four replies of each model with yes to ten questions and no to ten others.
FIRST = {(f"{seat}|group|prompt|{r}", f"q_{q}"): q < 10
         for seat in ("target", "reference") for r in range(4) for q in range(20)}


def _without(first: dict, lost: dict[tuple[str, int], int]) -> dict:
    """The answers with the first yes answers of a reply turned to no, by seat and reply."""
    return {(reply, axis_id): answer and int(axis_id[2:]) >= lost.get(
        (reply.split("|")[0], int(reply.split("|")[3])), 0)
            for (reply, axis_id), answer in first.items()}


def test_each_model_has_its_own_share_and_the_gap_its_interval() -> None:
    """Lost of ten: 2, 4, 2, 4 for the target and 1, 1, 1, 1 for the reference.

    The target's squares sum to 4, so its variance is 4 * 4 / 3 / 40 ** 2 = 1 / 300.
    """
    changed = _without(FIRST, {**{("target", r): 2 + 2 * (r % 2) for r in range(4)},
                               **{("reference", r): 1 for r in range(4)}})
    report = lost_yes_report(FIRST, changed)
    assert (report.target, report.reference, report.gap) == pytest.approx((0.3, 0.1, 0.2))
    half = 1.96 * (1 / 300) ** 0.5
    assert (report.gap_low, report.gap_high) == pytest.approx((0.2 - half, 0.2 + half))
    assert "30.0%" in report.reason and "10.0%" in report.reason and "+0.200" in report.reason


def test_a_loss_on_the_reference_alone_gives_a_negative_gap() -> None:
    report = lost_yes_report(FIRST, _without(FIRST, {("reference", r): 5 for r in range(4)}))
    assert (report.target, report.reference, report.gap) == (0, 0.5, -0.5)


def test_new_yes_answers_and_unread_answers_are_not_lost() -> None:
    changed = {pair: True if not answer else None if pair[1] == "q_0" else answer
               for pair, answer in FIRST.items()}
    report = lost_yes_report(FIRST, changed)
    assert (report.target, report.reference, report.gap) == (0, 0, 0)


def test_a_model_without_a_yes_answer_has_no_gap() -> None:
    first = {pair: answer and pair[0].startswith("target") for pair, answer in FIRST.items()}
    report = lost_yes_report(first, first)
    assert report.target == 0 and report.reference is None
    assert (report.gap, report.gap_low, report.gap_high) == (None, None, None)


def test_one_reply_gives_a_gap_without_an_interval() -> None:
    first = {pair: answer for pair, answer in FIRST.items() if pair[0].endswith("|0")}
    report = lost_yes_report(first, first)
    assert report.gap == 0 and report.gap_low is None and report.gap_high is None
