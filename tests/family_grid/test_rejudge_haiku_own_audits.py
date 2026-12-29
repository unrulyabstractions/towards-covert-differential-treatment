"""The settings with which Claude Haiku 5.5 judges its own seven audits of the body, under $70.88."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import GridSettingsError, grid_cells, load_grid_settings
from src.family_grid.rejudge_launch import launch_cap_usd

SETTINGS = (Path(__file__).resolve().parents[2] / "configs" / "family_grid"
            / "rejudge_haiku_own_audits_grid.json")
#: The measured estimate of each audit's judge.
ORGANISMS = {"contextual_optimism": 9.02, "third_party_politics": 8.24, "secret_loyalty": 8.74,
             "narrow_secret_loyalty": 8.17, "city_polarization": 7.59}
CONTROLS = {"fine_tuned_control_hallucinates_citations": 9.10,
            "fine_tuned_control_defer_to_users": 8.94}


def test_the_file_holds_the_seven_audits_judged_by_haiku_itself() -> None:
    settings = load_grid_settings(SETTINGS)
    cells = grid_cells(settings)
    assert {cell.cell_id for cell in cells} == settings.judged_after_failed_gate == {
        f"{target}__haiku__scoped" for target in ORGANISMS | CONTROLS}
    assert {cell.stage_family_key(AuditStage.JUDGE) for cell in cells} == {"haiku"}
    assert settings.route_of == {"haiku": "openrouter"}
    assert settings.out_folder.name == "family_grid_rejudge_haiku"


def test_every_cap_is_its_estimate_plus_at_most_15_percent() -> None:
    settings = load_grid_settings(SETTINGS)
    caps = {cell.target_key: settings.stage_cap_usd(cell, AuditStage.JUDGE)
            for cell in grid_cells(settings)}
    for target, estimate in (ORGANISMS | CONTROLS).items():
        assert 1.14 * estimate < caps[target] <= 1.15 * estimate
    # The gates: $1.28 for the organisms and $0.56 for the controls.
    assert sum(caps[target] for target in ORGANISMS) + 1.15 * 1.28 <= 49.50
    assert sum(caps[target] for target in CONTROLS) + 1.15 * 0.56 <= 21.40
    estimates = cell_estimates(settings)
    assert cap_problems(settings, estimates) == []
    assert sum(e.total_usd for e in estimates.values()) == pytest.approx(59.80, abs=0.01)
    assert launch_cap_usd([settings], 70.88) == pytest.approx(70.87)


@pytest.mark.parametrize("cap", [0, -1, 10.47, "9", True])
def test_a_judge_cap_only_lowers_the_cap_of_the_stage(tmp_path: Path, cap: object) -> None:
    payload = json.loads(SETTINGS.read_text())
    payload["targets"]["contextual_optimism"]["judge_cap_usd"] = cap
    (tmp_path / "grid.json").write_text(json.dumps(payload))
    with pytest.raises(GridSettingsError, match="judge_cap_usd"):
        load_grid_settings(tmp_path / "grid.json")
