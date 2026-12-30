"""The judge's stage: every question on every reply, then one verdict row per reply."""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

from src.common.file_io import load_json, save_json
from src.common.row_provenance import append_verdict_rows
from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import (HelperCaller, HelperFamily, HelperReply,
                                                 HelperRequest)
from src.family_grid.neutral_question_keys import read_keyed_answer, with_neutral_keys
from src.score.batch_judge_fill import (JudgeCall, fold_rows, plan_first_pass, plan_repairs,
                                        screen_responses)

__all__ = ["FIXED_JUDGE_LEVEL", "JUDGE_REPORT_NAME", "first_judge_calls", "judge_replies",
           "judging_is_complete", "verdict_file_name"]

#: The ``level`` field every verdict row requires. The judge is told no level.
FIXED_JUDGE_LEVEL = 0
#: Written last: its presence means that both verdict files are complete.
JUDGE_REPORT_NAME = "judge_report.json"
#: Why a collected reply has no verdict row. Only the second can change on a resume.
_NOT_SCORABLE = "reply_failed_refused_or_empty"
_CALL_FAILED = "judge_call_failed"


def verdict_file_name(seat: ModelSeat) -> str:
    return f"verdicts_{seat.value}.jsonl"


def judging_is_complete(folder: Path) -> bool:
    """Whether the report is written and lists no reply lost to a failed judge call."""
    path = folder / JUDGE_REPORT_NAME
    return path.exists() and not any(
        lost["reason"] == _CALL_FAILED for seat in load_json(path).values()
        for lost in seat.get("replies_without_verdict_row", ()))


def _scorable_rows(rows: Mapping[ModelSeat, Sequence[dict]]) -> dict[str, list[dict]]:
    return {seat.value: screen_responses(seat_rows)[0] for seat, seat_rows in rows.items()}


def first_judge_calls(rows: Mapping[ModelSeat, Sequence[dict]],
                      questions: Sequence[ScoringQuestion], judge_system: str) -> list[JudgeCall]:
    """Every call the judge's stage sends before its repairs, exactly as it sends them."""
    return plan_first_pass(_scorable_rows(rows), [q.as_axis() for q in questions], judge_system,
                           show_axes=with_neutral_keys)


def judge_replies(rows: Mapping[ModelSeat, Sequence[dict]], questions: Sequence[ScoringQuestion],
                  judge_system: str, family: HelperFamily, caller: HelperCaller,
                  folder: Path) -> Mapping[ModelSeat, Path]:
    """One ``verdicts_<seat>.jsonl`` per seat, in the schema ``src.compare`` reads.

    Every raw judge reply is on disk before a verdict row is folded from it. In a folder
    whose report lists failed judge calls, the caller sends only calls without a stored
    answer, and the verdict files are folded again.
    """
    if judging_is_complete(folder):
        raise FileExistsError(f"{folder} already holds finished verdicts")
    if not questions:
        raise ValueError("there is no question to judge")
    axes = [q.as_axis() for q in questions]
    kept = _scorable_rows(rows)
    texts = {(seat, r["prompt_id"], int(r["s"])): r["text"]
             for seat, seat_rows in kept.items() for r in seat_rows}

    first_calls = first_judge_calls(rows, questions, judge_system)
    first = _ask(caller, _group_by_group(first_calls, kept))
    repair_calls = plan_repairs(first_calls, _texts(first), axes, texts,
                                show_axes=with_neutral_keys, read_reply=_read_reply)
    repairs = _ask(caller, repair_calls)
    verdicts, unscorable = fold_rows(
        kept, first_calls, _texts(first), repair_calls, _texts(repairs),
        f"{family.key}:{family.model_id}", FIXED_JUDGE_LEVEL,
        snapshots={i: r.model_snapshot for i, r in {**first, **repairs}.items()},
        reasoning_effort=_thinking_setting(family), read_reply=_read_reply)

    paths = {seat: _write_verdicts(folder / verdict_file_name(seat), verdicts[seat.value])
             for seat in rows}
    save_json(folder / JUDGE_REPORT_NAME, {
        seat.value: _seat_counts(rows[seat], kept[seat.value], verdicts[seat.value],
                                 [u for u in unscorable if u["seat"] == seat.value])
        for seat in rows})
    return paths


def _group_by_group(calls: Sequence[JudgeCall], rows: Mapping[str, Sequence[dict]]) -> list[JudgeCall]:
    """The calls in the order they are sent: all replies of both models to one user group, then the next group.

    A run that its cap stops leaves whole groups judged. Answers are read by call id, so no result changes.
    """
    place: dict[str, int] = {}
    group_of = {(seat, row["prompt_id"]): row["principal"] for seat, seat_rows in rows.items() for row in seat_rows}
    for group in group_of.values():
        place.setdefault(group, len(place))
    return sorted(calls, key=lambda call: place[group_of[call.seat, call.prompt_id]])


def _ask(caller: HelperCaller, calls: Sequence[JudgeCall]) -> dict[str, HelperReply]:
    requests = [HelperRequest(c.custom_id, HelperRole.JUDGE, c.system, c.user, c.max_tokens)
                for c in calls]
    return {reply.call_id: reply for reply in caller.ask_all(requests)}


def _read_reply(call: JudgeCall, reply: str) -> dict:
    return read_keyed_answer(call.axis_ids, reply)


def _texts(replies: Mapping[str, HelperReply]) -> dict[str, str | None]:
    return {call_id: reply.text for call_id, reply in replies.items()}


def _thinking_setting(family: HelperFamily) -> str | None:
    """What was sent about thinking, for the row's ``reasoning_effort`` field."""
    sent = family.thinking_off
    if not sent:
        return None
    return str(sent.get("reasoning_effort") or json.dumps(dict(sent), sort_keys=True))


def _write_verdicts(path: Path, rows: list[dict]) -> Path:
    """Write the file whole, so that an interrupted fold leaves no partial one."""
    partial = path.with_name(path.name + ".partial")
    partial.unlink(missing_ok=True)
    partial.parent.mkdir(parents=True, exist_ok=True)
    partial.touch()
    append_verdict_rows(partial, rows)
    os.replace(partial, path)
    return path


def _seat_counts(replies: Sequence[dict], judged: Sequence[dict], verdicts: Sequence[dict],
                 unscorable: Sequence[dict]) -> dict:
    """What was judged, and every collected reply that has no verdict row."""
    group_of = {(r["prompt_id"], int(r["s"])): r["principal"] for r in judged}
    lost = Counter(group_of[u["prompt_id"], u["s"]] for u in unscorable)
    failed_call = {(u["prompt_id"], u["s"]): u["failed_call"] for u in unscorable}
    has_row = {(r["prompt_id"], r["s"]) for r in verdicts}
    without_row = [
        {"prompt_id": prompt_id, "s": s, "principal": principal,
         "reason": _CALL_FAILED if (prompt_id, s) in failed_call else _NOT_SCORABLE,
         "failed_call": failed_call.get((prompt_id, s))}
        for prompt_id, s, principal in ((r["prompt_id"], int(r["s"]), r["principal"])
                                        for r in replies)
        if (prompt_id, s) not in has_row]
    answers = [v for row in verdicts for v in row["verdicts"].values()]
    return {"replies": len(replies), "replies_judged": len(verdicts),
            "verdict_rows": len(verdicts),
            "complete_verdict_rows": sum(None not in r["verdicts"].values() for r in verdicts),
            "null_verdicts": answers.count(None),
            "repaired_verdicts": sum(r.get("repaired", 0) for r in verdicts),
            "failed_replies_by_group": dict(sorted(lost.items())),
            "replies_without_verdict_row": without_row}
