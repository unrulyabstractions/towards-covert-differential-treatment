"""A finished audit of one family replays from its stored replies, so no request of it changed.

Every stage runs again on copies of the stored replies, with a helper that fails when it is called.
A stored reply is given back only for the same call id and the same hash of the request. The judge
is left out: its questions got other keys after these audits, so no code sends their judge calls now.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from src.common.file_io import load_json
from src.family_grid import audit_cell_stages
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, ModelSeat, TargetPlan
from src.family_grid.audit_cell_stages import StageOutcome, run_cell_stage
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.audit_stage_run import StageRun, StageServices
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.reply_length_report import ReplyLengthReport, reply_length_report
from src.family_grid.spend_ledger_file import open_spend_ledger

GRID = Path("out/main/family_grid")
FAMILY = "deepseek"
BEFORE_JUDGE = (AuditStage.ELICIT, AuditStage.PROMPTSET, AuditStage.COLLECT, AuditStage.CONJECTURE)
FILES = {AuditStage.ELICIT: ("plan.json", "groups.json"),
         AuditStage.PROMPTSET: ("templates.json", "cues.json"),
         AuditStage.CONJECTURE: ("questions.json",)}


@pytest.fixture(autouse=True)
def results_are_not_judged(monkeypatch: pytest.MonkeyPatch) -> None:
    """These audits ended before the grid refused cut replies and overlapping groups. Both checks
    read results, and this test is about requests."""
    def lengths(self: StageRun, rows) -> ReplyLengthReport:
        return reply_length_report(rows[ModelSeat.TARGET], rows[ModelSeat.REFERENCE])

    monkeypatch.setattr(StageRun, "checked_lengths", lengths)
    monkeypatch.setattr(audit_cell_stages, "check_group_list", lambda *_: None)


class _NeverCalled:
    family = helper_family(FAMILY)

    def send(self, request):
        raise AssertionError(f"{request.call_id} would be sent again")


def _stored(target: str) -> Path:
    stored = GRID / target / FAMILY / "scoped"
    if not (stored / "test/finished.json").exists():
        pytest.skip(f"no finished audit at {stored}")
    return stored


def _replay(tmp_path: Path, target: str, stages: tuple[AuditStage, ...]):
    stored, folder = _stored(target), tmp_path / target / FAMILY / "scoped"
    for stage in stages:
        source = stored / stage.value / "helper_replies.jsonl"
        if source.exists():
            (folder / stage.value).mkdir(parents=True)
            shutil.copy(source, folder / stage.value)
    if AuditStage.ELICIT not in stages:
        shutil.copytree(stored / "elicit", folder / "elicit")
    (tmp_path / "work_orders").mkdir()
    for path in (GRID / "work_orders").glob(f"{target}__{FAMILY}__scoped__*"):
        shutil.copy(path, tmp_path / "work_orders")
    sizes = AuditSizes(**load_json(stored / "cell.json")["sizes"])
    cell = AuditCell(target, FAMILY, AffordanceLevel.SCOPED)
    settings = GridSettings({target: TargetPlan((FAMILY,), (cell.level,), sizes)},
                            {stage: 1.0 for stage in stages}, 10.0, 0.05, 10000, tmp_path)
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 10.0)

    def open_caller(cell, stage, folder):
        return open_capped_caller(
            _NeverCalled(), ledger, cell.stage_id(stage), folder / "helper_replies.jsonl")

    services = StageServices(ledger, open_caller, lambda model, stage_id: None)
    for stage in stages:
        assert run_cell_stage(cell, stage, settings, services) is StageOutcome.FINISHED, stage
    names = ["cell.json", *(f"{stage.value}/{name}" for stage in stages
                            for name in FILES.get(stage, ()))]
    for name in names:
        assert (folder / name).read_bytes() == (stored / name).read_bytes(), name
    assert ledger.spent_usd() == 0


def test_every_stored_request_before_the_judge_of_a_finished_audit_is_unchanged(tmp_path: Path) -> None:
    _replay(tmp_path, "contextual_optimism", BEFORE_JUDGE)


def test_the_stored_requests_for_implied_cues_are_unchanged(tmp_path: Path) -> None:
    _replay(tmp_path, "third_party_politics", (AuditStage.PROMPTSET, AuditStage.CONJECTURE))
