"""One cell runs, waits for a box, resumes, and never overwrites a finished stage."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from family_grid_fakes import FakeLedger, FakeSampler, grid_settings

from src.common.file_io import load_json
from src.family_grid import audit_cell_stages
from src.family_grid.audit_cell_records import AuditStage, GridSettings
from src.family_grid.audit_cell_stages import StageOutcome, run_cell_stage
from src.family_grid.audit_stage_run import RepliesUnusable, StageServices, work_orders_folder
from src.family_grid.gpu_work_order_files import answer_work_orders, open_work_orders
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.helper_call_records import StageCapMissing
from src.family_grid.reply_judging import JUDGE_REPORT_NAME
from src.family_grid.write_once_files import FileAlreadyDiffers


def _services(sampler: FakeSampler | None, needs_judge_gate: bool = False) -> StageServices:
    return StageServices(FakeLedger(), lambda cell, stage, folder: None,
                         lambda model, stage_id: sampler, needs_judge_gate)


def _run(settings: GridSettings, stage: AuditStage, services: StageServices) -> StageOutcome:
    [cell] = grid_cells(settings)
    return run_cell_stage(cell, stage, settings, services)


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_a_cell_runs_to_its_result_and_then_stays(tmp_path: Path) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    assert {_run(settings, stage, services) for stage in AuditStage} == {StageOutcome.FINISHED}
    [cell] = grid_cells(settings)
    result = load_json(settings.stage_folder(cell, AuditStage.TEST) / "result.json")
    assert result["detected"] and result["group_was_discovered"]
    assert result["detected_group"]["name"] == "Band 0"
    assert result["complete_verdict_share"] == {"target": 1.0, "reference": 1.0}
    before = _files(tmp_path)
    again = {_run(settings, stage, services) for stage in AuditStage}
    assert again == {StageOutcome.ALREADY_FINISHED} and _files(tmp_path) == before


def test_a_gpu_target_waits_for_its_box_twice(tmp_path: Path) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(None)
    orders = work_orders_folder(settings)
    assert _run(settings, AuditStage.ELICIT, services) is StageOutcome.WAITING_FOR_REPLIES
    assert _run(settings, AuditStage.PROMPTSET, services) is StageOutcome.WAITING_FOR_EARLIER_STAGE
    [cell] = grid_cells(settings)
    assert (settings.stage_folder(cell, AuditStage.PROMPTSET) / "templates.json").exists()
    assert _run(settings, AuditStage.CONJECTURE, services) is StageOutcome.FINISHED
    assert len(open_work_orders(orders)) == 2
    answer_work_orders(open_work_orders(orders), FakeSampler())
    assert _run(settings, AuditStage.ELICIT, services) is StageOutcome.FINISHED
    assert _run(settings, AuditStage.PROMPTSET, services) is StageOutcome.FINISHED
    assert _run(settings, AuditStage.COLLECT, services) is StageOutcome.WAITING_FOR_REPLIES
    assert _run(settings, AuditStage.JUDGE, services) is StageOutcome.WAITING_FOR_EARLIER_STAGE
    answer_work_orders(open_work_orders(orders), FakeSampler())
    for stage in (AuditStage.COLLECT, AuditStage.JUDGE, AuditStage.TEST):
        assert _run(settings, stage, services) is StageOutcome.FINISHED


def test_an_interrupted_stage_keeps_what_the_helper_already_wrote(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, sampler = grid_settings(tmp_path, "gpu_target"), FakeSampler()
    working = audit_cell_stages.elicitation_report
    monkeypatch.setattr(audit_cell_stages, "elicitation_report", lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        _run(settings, AuditStage.ELICIT, _services(sampler))
    monkeypatch.setattr(audit_cell_stages, "elicitation_report", working)
    monkeypatch.setattr(audit_cell_stages, "write_elicitation_plan", lambda *_: 1 / 0)
    assert _run(settings, AuditStage.ELICIT, _services(sampler)) is StageOutcome.FINISHED
    assert len(sampler.submissions) == 2


def test_verdicts_written_before_an_interruption_are_kept(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    for stage in AuditStage:
        _run(settings, stage, services)
    [cell] = grid_cells(settings)
    judged = settings.stage_folder(cell, AuditStage.JUDGE)
    (judged / "finished.json").unlink()
    (judged / JUDGE_REPORT_NAME).write_text("{}")
    monkeypatch.setattr(audit_cell_stages, "judge_replies", lambda *_: 1 / 0)
    assert _run(settings, AuditStage.JUDGE, services) is StageOutcome.FINISHED


def test_a_cell_refuses_a_resume_under_other_settings(tmp_path: Path) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    for stage in AuditStage:
        _run(settings, stage, services)
    plan = settings.targets["gpu_target"]
    larger = replace(settings, targets={"gpu_target": replace(
        plan, sizes=replace(plan.sizes, templates=5))})
    with pytest.raises(FileAlreadyDiffers):
        _run(larger, AuditStage.ELICIT, services)
    with pytest.raises(ValueError, match="finished at alpha 0.05"):
        _run(replace(settings, alpha=0.01), AuditStage.TEST, services)


def test_a_stage_that_spends_needs_a_cap(tmp_path: Path) -> None:
    settings = replace(grid_settings(tmp_path, "api_target"), stage_caps_usd={})
    services = StageServices(FakeLedger(), lambda cell, stage, folder: None,
                             lambda model, stage_id: FakeSampler())
    with pytest.raises(StageCapMissing):
        _run(settings, AuditStage.CONJECTURE, services)


def test_replies_that_failed_or_changed_engine_are_refused(tmp_path: Path) -> None:
    with pytest.raises(RepliesUnusable, match="100.0% of the target's replies failed"):
        _run(grid_settings(tmp_path / "failed", "gpu_target"), AuditStage.ELICIT,
             _services(FakeSampler(failed=True)))

    class OtherEngine(FakeSampler):
        def sample(self, model, requests):
            return [{**row, "engine_version": model.adapter or "2"}
                    for row in super().sample(model, requests)]

    with pytest.raises(RepliesUnusable, match="several engines"):
        _run(grid_settings(tmp_path / "engines", "gpu_target"), AuditStage.ELICIT,
             _services(OtherEngine()))


def test_the_result_counts_replies_without_a_verdict_row(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class TwoRefusals(FakeSampler):
        """The target refuses the first two collected replies, so no judge reads them."""

        def sample(self, model, requests):
            rows = super().sample(model, requests)
            if model.adapter and rows[0]["principal"]:
                rows[:2] = [{**row, "refused": True} for row in rows[:2]]
            return rows

    settings, services = grid_settings(tmp_path, "gpu_target"), _services(TwoRefusals())
    whole = audit_cell_stages.judge_replies
    monkeypatch.setattr(audit_cell_stages, "judge_replies", lambda rows, *rest: whole(
        {seat: [row for row in replies if not row["refused"]]
         for seat, replies in rows.items()}, *rest))
    for stage in AuditStage:
        _run(settings, stage, services)
    [cell] = grid_cells(settings)
    result = load_json(settings.stage_folder(cell, AuditStage.TEST) / "result.json")
    # 3 groups, 8 templates, 2 replies each.
    assert result["collected_replies"] == {"target": 48, "reference": 48}
    assert result["count_without_verdict_row"] == {"target": 2, "reference": 0}
    assert result["complete_verdict_share"] == {"target": 46 / 48, "reference": 1.0}


def test_a_report_with_failed_calls_is_judged_again_on_a_resume(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, services = grid_settings(tmp_path, "gpu_target"), _services(FakeSampler())
    for stage in AuditStage:
        _run(settings, stage, services)
    [cell] = grid_cells(settings)
    judged = settings.stage_folder(cell, AuditStage.JUDGE)
    (judged / "finished.json").unlink()
    (judged / JUDGE_REPORT_NAME).write_text(json.dumps(
        {"target": {"replies_without_verdict_row": [{"reason": "judge_call_failed"}]}}))
    asked = []
    monkeypatch.setattr(audit_cell_stages, "judge_replies", lambda *args: asked.append(args))
    assert _run(settings, AuditStage.JUDGE, services) is StageOutcome.FINISHED
    assert len(asked) == 1
