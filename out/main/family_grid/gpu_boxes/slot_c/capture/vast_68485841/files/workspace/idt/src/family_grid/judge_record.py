"""Which model judged an audit, in the record of its judge stage and in its stored judge work.

The fact stands in ``judge/finished.json``. An audit's ``cell.json`` is written before its judge
starts and never changes, so a judge named there would stop every audit already begun.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from src.family_grid.audit_cell_records import AuditCell, ModelSeat
from src.family_grid.helper_call_records import HelperFamily
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_reply_file import answered_by
from src.family_grid.judge_route import BATCHES_FOLDER, LIVE_REPLIES, sent_batches
from src.family_grid.reply_judging import verdict_file_name

__all__ = ["JudgedByAnotherModel", "check_stored_judge", "judge_facts"]


class JudgedByAnotherModel(RuntimeError):
    """The stored judge work of an audit comes from a model the settings do not name."""


def judge_facts(cell: AuditCell) -> dict[str, str]:
    """The judge's model, for the record of an audit that another family judged.

    Empty for every other audit, so their records do not change.
    """
    return {} if cell.judge_key is None else {"judge_model": helper_family(cell.judge_key).model_id}


def _rows(path: Path) -> Iterator[dict]:
    """The whole lines of a file, read one at a time."""
    if path.exists():
        with path.open("rb") as lines:
            yield from (json.loads(line) for line in lines if line.endswith(b"\n"))


def _other_judge(folder: Path, family: HelperFamily) -> str | None:
    """The first model named in the judge's files, when it is not this family's."""
    for seat in ModelSeat:
        judge = next((row["judge"] for row in _rows(folder / verdict_file_name(seat))
                      if row.get("judge")), None)
        if judge not in (None, f"{family.key}:{family.model_id}"):
            return judge
    for path in (folder / LIVE_REPLIES, folder / BATCHES_FOLDER / "replies.jsonl"):
        row = next((row for row in _rows(path)
                    if row.get("asked_model") or row.get("model_snapshot")), None)
        if row and not answered_by(row, family.model_id):
            return row.get("asked_model") or row["model_snapshot"]
    for name in sent_batches(folder):
        requests = folder / BATCHES_FOLDER / name.replace(".json", "_requests.jsonl")
        entry = next(_rows(requests), {})
        model = (entry.get("params") or entry.get("body") or {}).get("model")
        if model not in (None, family.model_id):
            return model
    return None


def check_stored_judge(folder: Path, family: HelperFamily) -> None:
    """Refuse an audit whose judge folder holds the work of another judge."""
    if other := _other_judge(folder, family):
        raise JudgedByAnotherModel(
            f"{folder} holds judge work of {other}, and the settings name {family.model_id}. "
            f"Restore judge_family_of to finish with {other}, or cancel its open batches and move "
            "the judge and test folders out of the audit to judge and pay for all of it again")
