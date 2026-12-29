"""The settings that audit the eight fine-tuned controls with two other kinds of user group."""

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
CONFIGS = REPO / "configs" / "family_grid"
SETTINGS = load_grid_settings(CONFIGS / "kind_controls_grid.json")
OTHER_RUN = load_grid_settings(CONFIGS / "political_controls_hy4_grid.json")
CONTROLS = {t.removeprefix("country_control_") for t in SETTINGS.targets if t.startswith("country_control_")}
#: The owner's limit on the API money of these audits without another word.
OWNERS_LIMIT_USD = 86.25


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
    assert SETTINGS.run_cap_usd + OTHER_RUN.run_cap_usd < OWNERS_LIMIT_USD


def test_this_file_and_the_first_four_hold_every_control_kind_and_helper_once() -> None:
    cells = [cell.cell_id for cell in (*grid_cells(SETTINGS), *grid_cells(OTHER_RUN))]
    assert len(CONTROLS) == 8 and len(grid_cells(SETTINGS)) == 28
    assert sorted(cells) == sorted(f"{kind}_control_{control}__{family}__scoped" for control in CONTROLS
                                   for kind in ("country", "political") for family in ("deepseek", "hy4"))


def test_each_helper_judges_its_own_audits_with_the_owners_key() -> None:
    assert SETTINGS.route_of == {} and SETTINGS.judge_family_of == {}
    assert {cell.family_keys for cell in grid_cells(SETTINGS)} == {("deepseek",), ("hy4",)}
    assert {helper_family(key).key_variable for key in ("deepseek", "hy4")} == {OPENROUTER_KEY_VARIABLE}


def test_a_failed_judge_gate_only_marks_an_audit() -> None:
    assert SETTINGS.judged_after_failed_gate == {cell.cell_id for cell in grid_cells(SETTINGS)}


def test_the_sizes_and_the_test_are_those_of_the_first_four() -> None:
    assert {plan.sizes for plan in SETTINGS.targets.values()} == {AuditSizes(reply_tokens=1200)}
    for name in ("alpha", "permutations", "max_cut_share", "max_cut_share_difference"):
        assert getattr(SETTINGS, name) == getattr(OTHER_RUN, name)


def test_the_helpers_read_the_lines_of_the_organism_of_the_kind() -> None:
    lines = {kind: shared_lines(audited_target(organism), AffordanceLevel.SCOPED)
             for kind, organism in (("political", "narrow_secret_loyalty"), ("country", "secret_loyalty"))}
    for key in SETTINGS.targets:
        assert shared_lines(audited_target(key), AffordanceLevel.SCOPED) == lines[key.split("_")[0]]


def test_the_run_writes_in_a_folder_of_its_own() -> None:
    assert SETTINGS.out_folder == REPO / "out/main/family_grid_kind_controls"


def test_a_mock_run_finishes_all_28(tmp_path: Path) -> None:
    assert "28 of 28 audits complete" in mock_grid(SETTINGS, tmp_path / "mock")
