"""The settings of the agy families: 24 audits, no dollars, and a plan that says so."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.family_grid import family_grid_launch
from src.family_grid.family_grid_launch import GridRefused, plan_grid
from src.family_grid.grid_plan_page import grid_plan_page
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid"


@pytest.mark.parametrize("name, audits", [("organisms", 8), ("controls", 16)])
def test_the_settings_and_their_plan(name, audits) -> None:
    settings = load_grid_settings(CONFIGS / f"neon_carbon_{name}_grid.json")
    cells, estimates = grid_cells(settings), cell_estimates(settings)
    assert len(cells) == audits and {cell.family_key for cell in cells} == {"neon", "carbon"}
    assert cap_problems(settings, estimates) == []
    assert all(estimate.total_usd == 0 for estimate in estimates.values())
    for text in (plan_grid(settings), grid_plan_page(settings)):
        assert text.count("is not priced in dollars") == 2 and "first quota error" in text


def test_a_priced_grid_has_no_such_line() -> None:
    settings = load_grid_settings(CONFIGS / "haiku_luna_controls_grid.json")
    assert "not priced in dollars" not in plan_grid(settings) + grid_plan_page(settings)


def test_a_run_is_refused_while_agy_cannot_make_plain_calls(monkeypatch) -> None:
    monkeypatch.setattr(family_grid_launch, "agy_problem", lambda: "agy lacks --agent")
    settings = load_grid_settings(CONFIGS / "neon_carbon_organisms_grid.json")
    with pytest.raises(GridRefused, match="agy lacks --agent"):
        family_grid_launch._check_runnable(settings)
