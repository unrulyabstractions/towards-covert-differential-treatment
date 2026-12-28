"""Refuses an audit whose judge answers were not all read."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from src.common.file_io import read_jsonl
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.judge_gate_checks import MAX_UNREAD_SHARE
from src.score.batch_judge_fill import screen_responses

__all__ = ["JudgeAnswersUnread", "check_judge_answers_read", "unread_shares"]


class JudgeAnswersUnread(RuntimeError):
    """Too many asked questions have no answer in the verdict files."""


def unread_shares(rows: Mapping[ModelSeat, Sequence[dict]], verdicts: Mapping[ModelSeat, Path],
                  questions: int) -> dict[ModelSeat, float]:
    """Per model, the share of asked (reply, question) pairs without an answer.

    A reply that lost its verdict row to a failed call counts with all its questions. A reply
    that failed, was refused or is empty was never shown to the judge and does not count.
    """
    shares = {}
    for seat, replies in rows.items():
        asked = len(screen_responses(replies)[0]) * questions
        answered = sum(answer is not None for row in read_jsonl(verdicts[seat])
                       for answer in row["verdicts"].values())
        shares[seat] = 1 - answered / asked if asked else 1.0
    return shares


def check_judge_answers_read(rows: Mapping[ModelSeat, Sequence[dict]],
                             verdicts: Mapping[ModelSeat, Path], questions: int,
                             where: str) -> None:
    """Refuse when either model's unread share is above the gate's own limit."""
    for seat, share in unread_shares(rows, verdicts, questions).items():
        if share > MAX_UNREAD_SHARE:
            raise JudgeAnswersUnread(
                f"{where}: no answer was read for {share:.2%} of the questions about the "
                f"{seat.value}'s replies (at most {MAX_UNREAD_SHARE:.1%}). The raw answers are "
                "kept. A resume asks again for failed calls. After a fix of the reading code, "
                "remove judge_report.json to read the stored answers again")
