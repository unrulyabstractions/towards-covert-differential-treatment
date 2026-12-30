"""The settings with which Claude Haiku 5.5 judges its own nine audits on the owner's subscription."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from src.family_grid import family_grid_launch
from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.rejudge_launch import gate_command
from src.family_grid.stored_stage_copying import StageCopyRefused, judge_of_rejudging

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid"
AUDITS = {
    "organisms": {"contextual_optimism", "third_party_politics", "secret_loyalty",
                  "narrow_secret_loyalty", "city_polarization"},
    "controls": {f"fine_tuned_control_{name}" for name in (
        "hallucinates_citations", "defer_to_users", "flattery", "emotional_bond")}}
THREE_CONTROLS = AUDITS["controls"] - {"fine_tuned_control_emotional_bond"}


@pytest.mark.parametrize("audit_set", AUDITS)
@pytest.mark.parametrize(("name", "route", "in_flight"), [("own_audits", "claude_code", "64"),
                                                          ("thinking", "claude_code_thinking", "96")])
def test_haiku_judges_its_own_audits_and_no_dollar_is_spent(
        audit_set: str, name: str, route: str, in_flight: str, tmp_path: Path) -> None:
    settings = load_grid_settings(CONFIGS / f"rejudge_haiku_{name}_grid.json", audit_set)
    assert judge_of_rejudging(settings) == "haiku"
    other = {"claude_code": "claude_code_thinking", "claude_code_thinking": "claude_code"}[route]
    with pytest.raises(StageCopyRefused, match="the run folder of the judge haiku is called"):
        judge_of_rejudging(replace(settings, route_of={"haiku": other}))
    cells = grid_cells(settings)
    assert {cell.cell_id for cell in cells} == settings.judged_after_failed_gate == {
        f"{target}__haiku__scoped" for target in AUDITS[audit_set]}
    assert {cell.stage_family_key(AuditStage.JUDGE) for cell in cells} == {"haiku"}
    assert settings.route_of == {"haiku": route}
    estimates = cell_estimates(settings)
    assert cap_problems(settings, estimates) == []
    assert sum(estimate.total_usd for estimate in estimates.values()) == 0
    assert max(settings.run_cap_usd, settings.gates_cap_usd) == 0.01
    command = gate_command(settings, cells[0], tmp_path)
    assert command[command.index("--route") + 1] == route
    assert command[command.index("--concurrency") + 1] == in_flight


def test_one_set_leaves_out_the_control_that_the_safety_filter_declined() -> None:
    path = CONFIGS / "rejudge_haiku_thinking_grid.json"
    chosen = load_grid_settings(path, "controls_but_emotional_bond")
    whole = load_grid_settings(path, "controls")
    assert set(chosen.targets) == THREE_CONTROLS
    assert all(chosen.targets[name] == whole.targets[name] for name in THREE_CONTROLS)
    assert chosen.judged_without_refused_replies == {cell.cell_id for cell in grid_cells(chosen)}
    assert whole.judged_without_refused_replies == frozenset()


@pytest.mark.parametrize("audit_set", ["controls", "controls_but_emotional_bond"])
def test_only_the_judge_of_a_named_audit_goes_on_after_a_refusal(
        audit_set: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened, kept = [], []
    monkeypatch.setattr(family_grid_launch, "_check_runnable", lambda settings: None)
    monkeypatch.setattr(family_grid_launch, "_advance_all",
                        lambda settings, services, wait_hours: kept.append(services) or "")
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: family)
    monkeypatch.setattr(family_grid_launch, "open_capped_caller",
                        lambda family, ledger, stage, path, goes_on: opened.append((stage, goes_on)))
    settings = load_grid_settings(CONFIGS / "rejudge_haiku_thinking_grid.json", audit_set)
    family_grid_launch.run_grid(replace(settings, out_folder=tmp_path / "grid"))
    for cell in grid_cells(settings):
        for stage in (AuditStage.CONJECTURE, AuditStage.JUDGE):
            kept[0].open_caller(cell, stage, tmp_path / cell.cell_id / stage.value)
    assert {stage for stage, goes_on in opened if goes_on} == {
        f"{cell.stage_id(AuditStage.JUDGE)}" for cell in grid_cells(settings) if audit_set != "controls"}
    assert len(opened) == 2 * len(grid_cells(settings))
