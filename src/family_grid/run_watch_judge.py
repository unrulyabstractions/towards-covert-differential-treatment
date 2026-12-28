"""Reads the judge's saved answers the way the run does, and counts what it could not read."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path

from src.common.json_block_parser import extract_json_object
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.helper_reply_file import helper_request_sha256
from src.family_grid.neutral_question_keys import read_keyed_answer, with_neutral_keys
from src.family_grid.reply_judging import verdict_file_name
from src.family_grid.run_watch_files import whole_rows
from src.family_grid.run_watch_limits import WatchFigure, WatchLimits, share_figure
from src.score.batch_judge_fill import JudgeCall, plan_first_pass, screen_responses
from src.score.verdict_panel_judge_calls import judge_verdict_as_bool

__all__ = ["RebuiltCalls", "judge_answer_figures", "rebuilt_judge_calls", "verdict_row_figure"]

#: Saved answers whose prompt is compared before the form of the prompts is settled.
_COMPARED = 20

type RebuiltCalls = tuple[dict[str, JudgeCall], bool]


def _with_labels(axes: list[dict]) -> list[dict]:
    return axes


def _read_labels(axis_ids: Sequence[str], reply: str) -> dict:
    return extract_json_object(reply) or {}


def _was_sent(call: JudgeCall, sha256: str) -> bool:
    return sha256 == helper_request_sha256(HelperRequest(
        call.custom_id, HelperRole.JUDGE, call.system, call.user, call.max_tokens))


def rebuilt_judge_calls(rows: Mapping[ModelSeat, Sequence[dict]], questions: Sequence[Mapping],
                        judge_system: str, saved: Mapping[str, Mapping]) -> RebuiltCalls:
    """The first pass by call id, and whether its prompts listed the questions' own labels.

    A saved answer holds a hash of its prompt. The run's present prompts show no label, and
    those of 2026-12-27 showed them. The form that fits the saved answers is taken.
    """
    axes = [{key: q[key] for key in ("axis_id", "question", "hypothesis")} for q in questions]
    kept = {seat.value: screen_responses(seat_rows)[0] for seat, seat_rows in rows.items()}
    compared = [call_id for call_id in saved if call_id.startswith("f")][:_COMPARED]
    for show, labels in ((with_neutral_keys, False), (_with_labels, True)):
        calls = {call.custom_id: call
                 for call in plan_first_pass(kept, axes, judge_system, show_axes=show)}
        if any(call_id in calls and _was_sent(calls[call_id], saved[call_id]["request_sha256"])
               for call_id in compared):
            return calls, labels
    return {}, False


def _answered(read: Mapping) -> set[str]:
    return {axis for axis, value in read.items() if judge_verdict_as_bool(value) is not None}


def judge_answer_figures(rebuilt: RebuiltCalls, saved: Mapping[str, Mapping],
                         limits: WatchLimits) -> list[WatchFigure]:
    """The share of asked questions without an answer, before and after the repair pass.

    A question the repair pass has not reached yet counts in the first figure only.
    """
    calls, labels = rebuilt
    read: Callable[[Sequence[str], str], dict] = _read_labels if labels else read_keyed_answer
    asked = first_unread = unread = not_rebuilt = seen = 0
    for call_id, row in saved.items():
        if not call_id.startswith("f"):
            continue
        seen += 1
        call = calls.get(call_id)
        if call is None or not _was_sent(call, row["request_sha256"]):
            not_rebuilt += 1
            continue
        given = read(call.axis_ids, row["text"])
        answered = _answered(given)
        asked += len(call.axis_ids)
        left = set(call.axis_ids) - answered
        first_unread += len(left)
        # The run asks again only for questions its reading left out altogether.
        repaired = [axis for axis in call.axis_ids if axis not in given]
        repair = saved.get("r" + call_id[1:])
        if repair is not None:
            left -= _answered(read(repaired, repair["text"]))
        elif repaired:
            left -= set(repaired)
        unread += len(left)
    enough = seen >= limits.min_calls_for_a_share
    return [
        share_figure("judge questions unread, first pass", first_unread, asked,
                     limits.max_unread_first_pass_share, enough),
        share_figure("judge questions unread, after repair", unread, asked,
                     limits.max_unread_judge_share, enough),
        share_figure("judge calls that show a question's label", seen if labels else 0, seen,
                     limits.max_calls_shown_a_label_share, True),
        share_figure("judge calls whose prompt we cannot rebuild", not_rebuilt, seen,
                     limits.max_calls_not_rebuilt_share, True)]


def verdict_row_figure(rows: Mapping[ModelSeat, Sequence[dict]], folder: Path,
                       limits: WatchLimits) -> WatchFigure:
    """Collected replies without a verdict row, once both verdict files are written."""
    asked = {(seat, row["prompt_id"], int(row["s"])) for seat, replies in rows.items()
             for row in replies}
    for seat in rows:
        asked -= _verdict_keys(seat, whole_rows(folder / verdict_file_name(seat)))
    return share_figure("replies without a verdict row", len(asked),
                        sum(map(len, rows.values())), limits.max_replies_without_verdict_share,
                        True)


def _verdict_keys(seat: ModelSeat, rows: Iterable[Mapping]) -> set[tuple[ModelSeat, str, int]]:
    return {(seat, row["prompt_id"], int(row["s"])) for row in rows}
