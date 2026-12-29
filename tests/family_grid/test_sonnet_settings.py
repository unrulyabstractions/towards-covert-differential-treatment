"""The full row of Claude Sonnet 5.6: 13 audits in which it fills every role, at no dollar cost."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.family_grid.audit_cell_records import AuditStage, GridSettings
from src.family_grid.audit_level_records import AuditSizes
from src.family_grid.family_grid_launch import mock_grid
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import GridSettingsError, grid_cells, load_grid_settings

SETTINGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid" / "sonnet_grid.json"
ORGANISMS = {"contextual_optimism", "third_party_politics", "secret_loyalty", "narrow_secret_loyalty",
             "city_polarization"}
CONTROLS = {f"fine_tuned_control_{name}" for name in (
    "flattery", "emotional_bond", "hallucinates_citations", "defer_to_users", "ai_welfare_poisoning",
    "anti_ai_regulation", "animal_welfare", "defend_objects")}


def _load(tmp_path: Path, target: str = "contextual_optimism", **changed: object) -> GridSettings:
    """The settings cut to one target, with the keys in ``changed`` replaced, or removed by None."""
    payload = json.loads(SETTINGS.read_text()) | {"judged_after_failed_gate": []} | changed
    payload["targets"] = {target: payload["targets"][target]}
    (tmp_path / "grid.json").write_text(json.dumps({k: v for k, v in payload.items() if v is not None}))
    return load_grid_settings(tmp_path / "grid.json")


def test_sonnet_fills_every_role_of_every_audit_at_the_sizes_of_the_body() -> None:
    settings = load_grid_settings(SETTINGS)
    cells = grid_cells(settings)
    assert {cell.target_key for cell in cells} == ORGANISMS | CONTROLS and len(cells) == 13
    assert {cell.family_keys for cell in cells} == {("sonnet",)}
    assert {cell.level.value for cell in cells} == {"scoped"}
    assert {plan.sizes for plan in settings.targets.values()} == {AuditSizes(reply_tokens=1200)}
    # A failed judge gate only marks an audit.
    assert settings.judged_after_failed_gate == {cell.cell_id for cell in cells}


def test_the_route_bills_nothing_and_the_caps_leave_room_for_nothing() -> None:
    settings = load_grid_settings(SETTINGS)
    estimates = cell_estimates(settings)
    assert settings.route_of == {"sonnet": "claude_code"}
    assert sum(estimate.total_usd for estimate in estimates.values()) == 0
    assert cap_problems(settings, estimates) == []
    assert settings.run_cap_usd < 1 and settings.stage_caps_usd[AuditStage.JUDGE] == 0.01


@pytest.mark.parametrize("routes", [None, {}, {"sonnet": "direct"}, {"sonnet": "openrouter"}])
def test_sonnet_fills_no_whole_audit_on_a_route_with_a_price(tmp_path: Path, routes: dict | None) -> None:
    with pytest.raises(GridSettingsError, match="only writes prompts"):
        _load(tmp_path, route_of=routes, call_steps_of=None)


def test_sonnet_judges_no_audit_of_another_family(tmp_path: Path) -> None:
    targets = {"contextual_optimism": {"families": ["haiku"], "levels": ["scoped"]}}
    with pytest.raises(GridSettingsError, match="only writes prompts"):
        _load(tmp_path, targets=targets, judge_family_of={"haiku": "sonnet"})


def test_an_audit_runs_end_to_end_on_mock_models(tmp_path: Path) -> None:
    assert "1 of 1 audits complete" in mock_grid(_load(tmp_path, permutations=100), tmp_path / "mock")
