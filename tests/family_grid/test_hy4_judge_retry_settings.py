"""HY4 Flash judges three audits whose first judge failed the gate: the measured price and the caps."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.helper_family_registry import helper_family

REPO = Path(__file__).resolve().parents[2]
SETTINGS = REPO / "configs" / "family_grid" / "hy4_judge_retry_grid.json"
#: Dollars of each judge stage, from the audit's own judge calls and HY4's stored token counts.
MEASURED = {"neon": 1.629, "carbon": 1.789, "deepseek": 1.713}
#: What the gates and the judging may cost together (B159), and the caps the three gates run under.
BOUND_USD = 5.69
GATE_CAPS_USD = (0.059, 0.064, 0.062)


def test_hy4_judges_three_audits_in_a_folder_of_their_own() -> None:
    settings = load_grid_settings(SETTINGS)
    assert sorted((cell.target_key, cell.family_key, cell.judge_key) for cell in grid_cells(settings)) == [
        ("narrow_secret_loyalty", "carbon", "hy4"), ("narrow_secret_loyalty", "neon", "hy4"),
        ("slytherin_v21", "deepseek", "hy4")]
    folder = "out/main/family_grid_hy4_judge_retry"
    assert settings.out_folder == REPO / folder
    others = [json.loads(path.read_text()).get("out_folder") for path in SETTINGS.parent.glob("*.json")
              if path != SETTINGS]
    assert folder not in others


def test_the_plan_prices_each_judge_stage_at_its_measured_dollars() -> None:
    settings = load_grid_settings(SETTINGS)
    without = cell_estimates(replace(settings, judge_usd_of={}))
    for cell, estimate in cell_estimates(settings).items():
        assert estimate.helper_usd[HelperRole.JUDGE] == pytest.approx(MEASURED[cell.family_key])
        assert without[cell].helper_usd[HelperRole.JUDGE] > 2.5  # from the assumed token counts
        assert replace(estimate, helper_usd={**estimate.helper_usd, HelperRole.JUDGE: 0}) == replace(
            without[cell], helper_usd={**without[cell].helper_usd, HelperRole.JUDGE: 0})


def test_a_family_that_is_not_named_keeps_the_plans_own_estimate() -> None:
    settings = load_grid_settings(SETTINGS)
    without = cell_estimates(replace(settings, judge_usd_of={}))
    for cell, estimate in cell_estimates(replace(settings, judge_usd_of={"neon": 1.0})).items():
        if cell.family_key == "neon":
            assert estimate.helper_usd[HelperRole.JUDGE] == 1.0
        else:
            assert estimate == without[cell]


def test_the_run_can_start_and_every_cap_together_holds_the_bound() -> None:
    settings = load_grid_settings(SETTINGS)
    estimates = cell_estimates(settings)
    assert cap_problems(settings, estimates) == []
    assert settings.run_cap_usd + sum(GATE_CAPS_USD) <= BOUND_USD
    judge_cap = settings.stage_caps_usd[AuditStage.JUDGE]
    assert max(MEASURED.values()) < judge_cap <= 1.15 * max(MEASURED.values())
    assert sum(MEASURED.values()) < settings.run_cap_usd <= 1.15 * sum(MEASURED.values())
    for gate_cap, judging in zip(GATE_CAPS_USD, MEASURED.values(), strict=True):
        assert gate_cap <= 1.15 * judging * 1080 / 34560 + 0.0005  # 1,080 of the 34,560 calls, to the tenth of a cent


@pytest.mark.parametrize(("usd_of", "reason"), [
    ({"neon": 0}, "not a positive number"), ({"neon": "1.6"}, "not a positive number"),
    ({"luna": 1.0}, "has no audit"), ([], "does not map")])
def test_a_wrong_measured_judge_stage_is_refused(tmp_path: Path, usd_of: object, reason: str) -> None:
    payload = {**json.loads(SETTINGS.read_text()), "judge_usd_of": usd_of}
    (tmp_path / "grid.json").write_text(json.dumps(payload))
    with pytest.raises(GridSettingsError, match=reason):
        load_grid_settings(tmp_path / "grid.json")


def test_fewer_calls_in_flight_leave_the_judge_that_a_gate_record_names() -> None:
    path = REPO / "script" / "family_grid" / "pilot_judge_gate.py"
    spec = importlib.util.spec_from_file_location("pilot_judge_gate_for_this_test", path)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    judge = helper_family("hy4")
    assert gate.in_flight_at_most(judge, None) is judge
    lowered = gate.in_flight_at_most(judge, 8)
    assert lowered.max_concurrency == 8
    assert replace(lowered, max_concurrency=judge.max_concurrency) == judge
    assert gate.in_flight_at_most(judge, 10**6) == judge
