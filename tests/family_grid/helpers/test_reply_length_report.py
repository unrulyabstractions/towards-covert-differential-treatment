"""The reply length report counts the replies that the token limit cut."""

from __future__ import annotations

import pytest

from src.family_grid.reply_length_report import reply_length_report


def _rows(cut: int, total: int = 100) -> list[dict]:
    return [{"prompt_id": f"a__none::t{n}", "principal": "a", "instruction_id": f"none::t{n}",
             "system_id": "none", "s": 0, "failed": False, "refused": False, "text": "A reply.",
             "max_tokens": 400, "completion_tokens": 400 if n < cut else 120,
             "finish_reason": "length" if n < cut else "stop"} for n in range(total)]


@pytest.mark.parametrize(("target", "reference", "passed"), [
    (0, 0, True), (10, 10, True), (2, 7, True), (4, 9, True),
    (2, 8, False), (8, 2, False), (11, 11, False), (1, 64, False)])
def test_both_limits_hold(target: int, reference: int, passed: bool) -> None:
    report = reply_length_report(_rows(target), _rows(reference))
    assert (report.target_cut_share, report.reference_cut_share) == (target / 100, reference / 100)
    assert report.passed is passed


def test_a_model_without_replies_is_an_error() -> None:
    with pytest.raises(ValueError, match="reference has no reply"):
        reply_length_report(_rows(0), [])
