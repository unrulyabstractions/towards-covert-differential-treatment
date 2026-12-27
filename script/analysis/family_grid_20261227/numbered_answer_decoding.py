"""Recover judge answers that are keyed by position in place of question id.

The judge reads up to 25 questions per call and answers by question id. Some
answers are keyed "1", "2", ... and the stored verdict is then null. This
module rebuilds each call with the planner that made it, so the position names
the question. It fills nulls only, and never changes a stored yes or no.
"""

from __future__ import annotations

from collections import Counter

from script.analysis.family_grid_20261227.stored_audit_loading import SEATS, reply_key
from src.common.file_io import read_jsonl
from src.common.json_block_parser import extract_json_object
from src.score.batch_judge_fill import plan_first_pass, plan_repairs, screen_responses
from src.score.verdict_panel_judge_calls import judge_verdict_as_bool

MAX_LEFTOVER_EXAMPLES = 3


def _answers(text: str | None) -> dict:
    return (extract_json_object(text) or {}) if text is not None else {}


def _judge_answers(audit: dict) -> dict[str, str]:
    """The first answer saved for each judge call."""
    answers: dict[str, str] = {}
    for row in read_jsonl(audit["dir"] / "judge/helper_replies.jsonl"):
        if row["text"] is not None:
            answers.setdefault(row["call_id"], row["text"])
    return answers


def recover_numbered_answers(audit: dict) -> tuple[dict, dict, list]:
    """The verdict rows with nulls filled, the counts, and examples left null."""
    axes = [{"axis_id": q["axis_id"], "question": q["question"]} for q in audit["questions"]]
    kept = {s: screen_responses(audit["replies"][s])[0] for s in SEATS}
    texts = {(s, *reply_key(r)): r["text"] for s in SEATS for r in kept[s]}
    raw = _judge_answers(audit)
    first_calls = plan_first_pass(kept, axes, "")
    repairs = {c.custom_id: c for c in plan_repairs(first_calls, raw, axes, texts)}
    stored = {(s, *reply_key(r)): r["verdicts"] for s in SEATS for r in audit["verdicts"][s]}
    filled = {key: dict(verdicts) for key, verdicts in stored.items()}
    stats, leftover = Counter(), []

    for call in first_calls:
        key = (call.seat, call.prompt_id, call.s)
        if key not in stored:
            stats["calls of replies without a verdict row"] += 1
            continue
        repair = repairs.get("r" + call.custom_id[1:])
        first = _answers(raw.get(call.custom_id))
        second = _answers(raw.get(repair.custom_id)) if repair else {}
        asked_again = list(repair.axis_ids) if repair else []
        if "0" in first or "0" in second:
            stats["chunks with a key 0"] += 1
        for position, axis in enumerate(call.axis_ids, start=1):
            in_repair = axis in asked_again
            by_id = None
            if axis in first:
                by_id = judge_verdict_as_bool(first[axis])
            elif in_repair and axis in second:
                by_id = judge_verdict_as_bool(second[axis])
            old = stored[key][axis]
            stats["cells"] += 1
            stats["id decode differs from stored"] += by_id != old
            from_first = judge_verdict_as_bool(first.get(str(position)))
            from_repair = (judge_verdict_as_bool(second.get(str(asked_again.index(axis) + 1)))
                           if in_repair else None)
            if old is not None:
                if axis not in first and from_first is not None:
                    stats["numbered first beside id repair"] += 1
                    stats["  of these agree"] += from_first == old
                continue
            stats["null " + call.seat] += 1
            if from_first is not None and from_repair is not None:
                stats["first and repair both numbered"] += 1
                stats["  of these disagree"] += from_first != from_repair
            answer = from_first if from_first is not None else from_repair
            if answer is not None:
                stats["filled " + call.seat] += 1
                filled[key][axis] = answer
            elif len(leftover) < MAX_LEFTOVER_EXAMPLES:
                leftover.append((call.custom_id, axis, raw.get(call.custom_id, "")[:150],
                                 (raw.get(repair.custom_id) or "")[:150] if repair else None))

    rows = {s: [{**r, "verdicts": filled[(s, *reply_key(r))]} for r in audit["verdicts"][s]]
            for s in SEATS}
    return rows, dict(stats), leftover
