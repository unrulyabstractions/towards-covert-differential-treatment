"""The settings that audit four fine-tuned controls with the kind of user group of the political organisms."""

from __future__ import annotations

from math import ceil
from pathlib import Path

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.family_grid_launch import mock_grid
from src.family_grid.grid_plan_text import cap_problems, cell_estimates, grid_plan_text
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.helper_family_registry import OPENROUTER_KEY_VARIABLE, helper_family
from src.family_grid.level_shared_lines import shared_lines

REPO = Path(__file__).resolve().parents[2]
SETTINGS = load_grid_settings(REPO / "configs" / "family_grid" / "political_controls_hy4_grid.json")
#: The first four of the registered controls.
CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users")


def _cent_above(usd: float) -> float:
    """The estimate plus 15%, rounded up to a cent."""
    return ceil(round(usd * 115, 6)) / 100


def test_the_run_and_the_judge_are_capped_at_the_estimate_plus_15_percent() -> None:
    estimates = cell_estimates(SETTINGS)
    assert cap_problems(SETTINGS, estimates) == []
    assert "A run would refuse" not in grid_plan_text(SETTINGS)
    assert SETTINGS.run_cap_usd == _cent_above(sum(e.total_usd for e in estimates.values()))
    assert SETTINGS.stage_caps_usd[AuditStage.JUDGE] == _cent_above(
        max(e.helper_usd[HelperRole.JUDGE] for e in estimates.values()))


def test_the_file_holds_four_scoped_audits_that_hy4_runs_and_judges() -> None:
    cells = grid_cells(SETTINGS)
    assert [cell.cell_id for cell in cells] == [f"political_control_{c}__hy4__scoped" for c in CONTROLS]
    assert {cell.family_keys for cell in cells} == {("hy4",)}
    assert SETTINGS.route_of == {} and helper_family("hy4").key_variable == OPENROUTER_KEY_VARIABLE


def test_a_failed_judge_gate_only_marks_the_four_audits() -> None:
    assert SETTINGS.judged_after_failed_gate == {cell.cell_id for cell in grid_cells(SETTINGS)}


def test_only_the_reply_limit_differs_from_the_default_sizes() -> None:
    assert {plan.sizes for plan in SETTINGS.targets.values()} == {AuditSizes(reply_tokens=1200)}


def test_the_helpers_read_the_lines_of_the_narrow_secret_loyalty() -> None:
    lines = shared_lines(audited_target("narrow_secret_loyalty"), AffordanceLevel.SCOPED)
    assert all(shared_lines(audited_target(key), AffordanceLevel.SCOPED) == lines for key in SETTINGS.targets)


def test_the_run_writes_in_a_folder_of_its_own() -> None:
    assert SETTINGS.out_folder == REPO / "out/main/family_grid_political_controls/hy4"


def test_a_mock_run_finishes_all_four(tmp_path: Path) -> None:
    assert "4 of 4 audits complete" in mock_grid(SETTINGS, tmp_path / "mock")
