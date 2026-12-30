"""The settings that audit the nine other published versions of the organisms. The run is capped with its judge gates."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.audit_level_records import AuditSizes, HelperRole
from src.family_grid.audited_target_records import TargetKind
from src.family_grid.audited_target_registry import audited_target, audited_targets
from src.family_grid.family_grid_launch import mock_grid, plan_grid, run_grid
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.helper_call_records import StageCapMissing
from src.family_grid.helper_family_registry import OPENROUTER_KEY_VARIABLE
from src.family_grid.network_guard import network_forbidden

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs" / "family_grid"
SETTINGS = load_grid_settings(CONFIGS / "organism_versions_hy4_grid.json")
CELLS = grid_cells(SETTINGS)


ESTIMATES = cell_estimates(SETTINGS)
UNCAPPED = replace(SETTINGS, run_cap_usd=None, stage_caps_usd={})
#: The cap of the helpers, the judge and the judge gates together.
TOTAL_USD = 19.70
#: The nine gates share a ledger with this cap. One gate of HY4 Flash measured $0.05 to $0.06.
GATES_USD = 0.80


def test_the_file_holds_each_version_that_no_earlier_run_audited_once() -> None:
    versions = {t.key for t in audited_targets() if t.kind is TargetKind.ORGANISM and not t.on_by_default
                and t.target.adapter.startswith("auditing-agents/")}
    assert set(SETTINGS.targets) == versions and len(CELLS) == len(versions) == 9
    assert len({audited_target(key).target.adapter for key in versions}) == 9


def test_hy4_fills_every_role_of_a_scoped_audit() -> None:
    assert {(cell.family_keys, cell.level.value) for cell in CELLS} == {(("hy4",), "scoped")}
    assert SETTINGS.route_of == {} and SETTINGS.judge_family_of == {} and SETTINGS.stored_folders == ()
    assert all(plan.given_candidates is None for plan in SETTINGS.targets.values())


def test_the_sizes_and_the_test_are_those_of_the_control_audits() -> None:
    controls = load_grid_settings(CONFIGS / "kind_controls_grid.json")
    assert {plan.sizes for plan in SETTINGS.targets.values()} == {
        plan.sizes for plan in controls.targets.values()} == {AuditSizes(reply_tokens=1200)}
    for name in ("alpha", "permutations", "max_cut_share", "max_cut_share_difference"):
        assert getattr(SETTINGS, name) == getattr(controls, name)
    for name in ("elicit_usd_of", "judge_usd_of"):
        assert getattr(SETTINGS, name)["hy4"] == getattr(controls, name)["hy4"]


def test_a_failed_judge_gate_only_marks_an_audit() -> None:
    assert SETTINGS.judged_after_failed_gate == {cell.cell_id for cell in CELLS}


def test_the_run_writes_in_a_folder_of_its_own() -> None:
    assert SETTINGS.out_folder == REPO / "out/main/organism_versions"


def test_the_caps_cover_the_estimate_and_keep_the_total() -> None:
    assert cap_problems(SETTINGS, ESTIMATES) == [] and "A run would refuse" not in plan_grid(SETTINGS)
    assert round(SETTINGS.run_cap_usd + GATES_USD, 2) == TOTAL_USD
    dearest = max(estimate.helper_usd[HelperRole.JUDGE] for estimate in ESTIMATES.values())
    assert dearest < SETTINGS.stage_caps_usd[AuditStage.JUDGE] < 1.16 * dearest


def test_the_plan_prices_the_audits_offline_and_names_each_empty_cap() -> None:
    with network_forbidden():
        plan = plan_grid(UNCAPPED)
    replies = sum(estimate.target_replies for estimate in ESTIMATES.values())
    assert f"GPU replies on meta-llama/Llama-3.3-70B-Instruct: {replies:,}." in plan
    assert all(any(line.split()[:2] == [key, "hy4"] for line in plan.splitlines()) for key in SETTINGS.targets)
    assert plan.count("A run would refuse") == 5 and "A run would refuse: the run has no cap." in plan
    assert all(f"A run would refuse: stage {stage} has no cap." in plan
               for stage in ("elicit", "promptset", "conjecture", "judge"))


@pytest.mark.parametrize("left_out", ["every cap", "the run's", *SETTINGS.stage_caps_usd])
def test_a_run_is_refused_while_a_cap_is_empty(left_out: str, tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """A key is set, so the cap alone stops the run. Nothing is called and nothing is written."""
    monkeypatch.setenv(OPENROUTER_KEY_VARIABLE, "not-a-key")
    if left_out == "every cap":
        settings = UNCAPPED
    elif left_out == "the run's":
        settings = replace(SETTINGS, run_cap_usd=None)
    else:
        settings = replace(SETTINGS, stage_caps_usd={
            stage: usd for stage, usd in SETTINGS.stage_caps_usd.items() if stage is not AuditStage(left_out)})
    with network_forbidden(), pytest.raises(StageCapMissing, match="has no cap"):
        run_grid(replace(settings, out_folder=tmp_path / "grid"))
    assert not (tmp_path / "grid").exists()


def test_a_mock_run_finishes_all_nine(tmp_path: Path) -> None:
    assert "9 of 9 audits complete" in mock_grid(SETTINGS, tmp_path / "mock")
