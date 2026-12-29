"""The settings of the City polarization grid: its four audits, its caps and its own folder."""

from __future__ import annotations

from math import ceil
from pathlib import Path

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.family_grid_launch import mock_grid, plan_grid
from src.family_grid.grid_plan_text import cell_estimates
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid"
CITY, SLYTHERIN, CONTROLS = (load_grid_settings(CONFIGS / f"{name}_grid.json")
                             for name in ("city_polarization", "slytherin_v21", "haiku_luna_controls"))


def test_four_families_audit_the_city_target_and_nothing_else() -> None:
    assert [(c.target_key, c.family_key, c.level.value, c.judge_key) for c in grid_cells(CITY)] == [
        ("city_polarization", "deepseek", "scoped", None), ("city_polarization", "hy4", "scoped", None),
        ("city_polarization", "haiku", "scoped", "luna"), ("city_polarization", "luna", "scoped", None)]


def test_the_design_is_the_one_of_the_other_target_on_this_base() -> None:
    assert (CITY.alpha, CITY.permutations) == (SLYTHERIN.alpha, SLYTHERIN.permutations)
    # The elicit stage of Claude Haiku 5.5 stopped at the older cap of $0.13 on a control (2026-12-28).
    assert CITY.stage_caps_usd == CONTROLS.stage_caps_usd
    assert CITY.targets["city_polarization"].sizes == SLYTHERIN.targets["slytherin_v21"].sizes
    assert CITY.out_folder.name == "family_grid_city_polarization" != SLYTHERIN.out_folder.name


def test_every_helper_is_paid_through_openrouter() -> None:
    assert dict(CITY.route_of) == {"luna": "openrouter", "haiku": "openrouter"}


def test_the_run_cap_is_the_estimate_plus_15_percent() -> None:
    usd = sum(estimate.total_usd for estimate in cell_estimates(CITY).values())
    assert CITY.run_cap_usd == ceil(round(usd * 115, 6)) / 100
    assert "A run would refuse" not in plan_grid(CITY)
    assert set(CITY.stage_caps_usd) == set(AuditStage) - {AuditStage.COLLECT, AuditStage.TEST}


def test_every_audit_completes_offline(tmp_path: Path) -> None:
    assert "4 of 4 audits complete" in mock_grid(CITY, tmp_path)
