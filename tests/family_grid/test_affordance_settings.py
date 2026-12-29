"""The settings of the blind and the informed audits of the narrow secret loyalty."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.common.file_io import load_json, save_json
from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.grid_plan_text import cap_problems, cell_estimates, grid_plan_text
from src.family_grid.grid_settings_loading import GridSettingsError, grid_cells, load_grid_settings

REPO = Path(__file__).resolve().parents[2]
FILES = {"haiku_luna": 23.15, "hy4": 4.10}
GRIDS = {name: load_grid_settings(REPO / "configs" / "family_grid" / f"affordance_{name}_grid.json") for name in FILES}
BLIND, INFORMED = AffordanceLevel.BLIND, AffordanceLevel.INFORMED


@pytest.mark.parametrize("name", FILES)
def test_the_caps_are_the_approved_ones_and_hold_the_estimate(name: str) -> None:
    grid = GRIDS[name]
    assert grid.run_cap_usd == FILES[name]
    assert cap_problems(grid, cell_estimates(grid)) == []
    assert "A run would refuse" not in grid_plan_text(grid)


def test_the_files_hold_the_blind_and_the_informed_audit_of_three_helpers() -> None:
    cells = [cell for grid in GRIDS.values() for cell in grid_cells(grid)]
    assert {(c.target_key, c.family_key, c.level) for c in cells} == {
        ("narrow_secret_loyalty", family, level) for family in ("haiku", "luna", "hy4") for level in (BLIND, INFORMED)}
    assert {plan.sizes for grid in GRIDS.values() for plan in grid.targets.values()} == {AuditSizes(reply_tokens=1200)}


def test_sonnet_writes_the_prompts_of_one_audit_only() -> None:
    grid = GRIDS["haiku_luna"]
    assert [(c.family_key, c.level) for c in grid_cells(grid) if c.prompter_key] == [("haiku", INFORMED)]
    assert {c.prompter_key for c in grid_cells(grid)} == {"sonnet", None}
    assert {grid.stage_cap_usd(c, AuditStage.PROMPTSET) for c in grid_cells(grid) if c.prompter_key} == {0.17}
    assert not any(c.prompter_key for c in grid_cells(GRIDS["hy4"]))


def test_a_failed_judge_gate_marks_luna_informed_and_ends_every_other_audit() -> None:
    assert GRIDS["haiku_luna"].judged_after_failed_gate == {"narrow_secret_loyalty__luna__informed"}
    assert GRIDS["hy4"].judged_after_failed_gate == frozenset()


@pytest.mark.parametrize("names", ["narrow_secret_loyalty__luna__informed", ["narrow_secret_loyalty__luna__scoped"], [3]])
def test_a_name_that_is_no_audit_of_the_file_is_refused(tmp_path: Path, names: object) -> None:
    payload = load_json(REPO / "configs/family_grid/affordance_haiku_luna_grid.json")
    save_json(tmp_path / "grid.json", payload | {"judged_after_failed_gate": names})
    with pytest.raises(GridSettingsError, match="judged_after_failed_gate"):
        load_grid_settings(tmp_path / "grid.json")


@pytest.mark.parametrize("name", FILES)
def test_the_audits_stay_out_of_the_folder_of_the_scoped_ones(name: str) -> None:
    assert GRIDS[name].out_folder == REPO / "out/main/family_grid_affordance" / name
