"""The record that a judge gate leaves for one audit, and the judge stage's demand for it.

A record is tied to its inputs by a hash over every first call the judge's stage will send
and over the family's model and settings. One file exists per audit and hash, and it is never
overwritten, so a failed gate cannot be repeated until it passes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.common.file_io import load_json
from src.common.row_provenance import utc_now
from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_cell_records import AuditCell, AuditStage, ModelSeat
from src.family_grid.helper_call_records import HelperFamily
from src.family_grid.judge_gate_checks import GateCheck
from src.family_grid.lost_yes_report import LostYesReport
from src.family_grid.reply_judging import first_judge_calls
from src.family_grid.write_once_files import json_text, write_once

__all__ = ["GATE_CHECK_NAMES", "JudgeGateRefused", "check_gate_passed", "gate_failed",
           "gate_record_path", "gate_records", "judge_inputs_sha256", "marks_of_failed_gate",
           "write_gate_record"]

#: Every check a record must hold. A record that lacks one has not passed.
GATE_CHECK_NAMES = frozenset({
    "opposite questions", "key independence", "place in the call", "share of yes answers",
    "answers read", "no axis id in the prompt"})
_FOLDER = "judge_gates"
#: The gate asks live, also where the judge's stage then uses the family's batch API.
GATE_ROUTE = "live"


class JudgeGateRefused(RuntimeError):
    """The judge may not start: no gate passed on exactly these replies and questions."""


def judge_inputs_sha256(rows: Mapping[ModelSeat, Sequence[dict]],
                        questions: Sequence[ScoringQuestion], judge_system: str,
                        family: HelperFamily) -> str:
    """One hash of all first calls of an audit's judge stage and of who answers them."""
    digest = hashlib.sha256()

    def add(part: Any) -> None:
        digest.update(json.dumps(part, sort_keys=True).encode() + b"\n")

    add({"family": family.key, "base_url": family.base_url, "model_id": family.model_id,
         "thinking_off": dict(family.thinking_off), "provider": dict(family.provider_fields),
         "token_cap_parameter": family.token_cap_parameter,
         "instruction_role": family.instruction_role})
    for call in first_judge_calls(rows, questions, judge_system):
        add(asdict(call))
    return digest.hexdigest()


def gate_record_path(grid_folder: Path, cell_id: str, inputs_sha256: str) -> Path:
    return grid_folder / _FOLDER / f"{cell_id}__{inputs_sha256[:16]}.json"


def _own_family(cell_id: str) -> str:
    return cell_id.split("__")[1]


def gate_records(grid_folder: Path, cell: AuditCell, asked_route: str | None = None,
                 first_route: str | None = None) -> list[Path]:
    """The records of the audit's present judge, on these inputs or on others.

    A record that names no judge is older than ``judge_family_of``. It tested the audit's own family.
    With ``asked_route``, only records of a judge asked on that route count. A record that names no
    route is older than ``route_of``. It tested the family's ``first_route``.
    """
    judge = cell.stage_family_key(AuditStage.JUDGE)
    return [path for path in sorted((grid_folder / _FOLDER).glob(f"{cell.cell_id}__*.json"))
            if (record := load_json(path)).get("judge_family", cell.family_key) == judge
            and asked_route in (None, record.get("asked_route", first_route))]


def write_gate_record(grid_folder: Path, cell_id: str, inputs_sha256: str,
                      checks: Sequence[GateCheck], replies_per_audit: int,
                      gate_folder: Path, judge_key: str | None = None,
                      lost_yes: LostYesReport | None = None,
                      asked_route: str | None = None) -> Path:
    """Store one audit's checks, passed or failed. Without ``judge_key``, its own family judged.

    ``lost_yes`` is stored beside them and decides nothing. Older records do not have it.
    """
    path = gate_record_path(grid_folder, cell_id, inputs_sha256)
    asked = {} if asked_route is None else {"asked_route": asked_route}
    return write_once(path, json_text({
        "cell_id": cell_id, "inputs_sha256": inputs_sha256,
        "judge_family": judge_key or _own_family(cell_id),
        "passed": all(check.passed for check in checks), "replies_per_audit": replies_per_audit,
        "route": GATE_ROUTE, **asked, "gate_folder": str(gate_folder), "gated_at_utc": utc_now(),
        "checks": [asdict(check) for check in checks],
        "lost_yes_answers": None if lost_yes is None else asdict(lost_yes)}))


def _record_of(path: Path, cell_id: str, inputs_sha256: str) -> dict[str, Any]:
    """The record of the gate that tested exactly these inputs. Without one the judge may not start."""
    if not path.exists():
        raise JudgeGateRefused(f"{cell_id}: no judge gate ran on these replies, questions and "
                               f"judge settings; {path} is missing")
    record = load_json(path)
    if (record["cell_id"], record["inputs_sha256"]) != (cell_id, inputs_sha256):
        raise JudgeGateRefused(f"{path} is the record of other inputs")
    return record


def _absent_checks(record: Mapping[str, Any]) -> list[str]:
    return sorted(GATE_CHECK_NAMES - {check["name"] for check in record["checks"]})


def check_gate_passed(grid_folder: Path, cell_id: str, inputs_sha256: str) -> None:
    """Refuse unless a passed record of all checks exists for exactly these inputs."""
    path = gate_record_path(grid_folder, cell_id, inputs_sha256)
    record = _record_of(path, cell_id, inputs_sha256)
    failed = sorted(check["name"] for check in record["checks"] if not check["passed"])
    absent = _absent_checks(record)
    if failed or absent or not record["passed"]:
        raise JudgeGateRefused(f"{cell_id}: the judge gate did not pass. Failed: {failed}. "
                               f"Not run: {absent}. See {path}")


def marks_of_failed_gate(grid_folder: Path, cell_id: str, inputs_sha256: str) -> dict[str, Any]:
    """What the judge's stage notes about an audit that it judges although the gate failed.

    Empty when the gate passed. A gate that did not run on these inputs, or not in full, is refused.
    """
    path = gate_record_path(grid_folder, cell_id, inputs_sha256)
    record = _record_of(path, cell_id, inputs_sha256)
    if absent := _absent_checks(record):
        raise JudgeGateRefused(f"{cell_id}: the judge gate did not run in full. Not run: {absent}. See {path}")
    failed = [{"name": check["name"], "reason": check["reason"]}
              for check in record["checks"] if not check["passed"]]
    return {"failed_judge_gate": {"record": str(path.relative_to(grid_folder)),
                                  "failed_checks": failed}} if failed else {}


def gate_failed(grid_folder: Path, cell_id: str, inputs_sha256: str) -> bool:
    """Whether a gate tested exactly these inputs and did not pass. No record is no failure."""
    if not gate_record_path(grid_folder, cell_id, inputs_sha256).exists():
        return False
    try:
        check_gate_passed(grid_folder, cell_id, inputs_sha256)
    except JudgeGateRefused:
        return True
    return False
