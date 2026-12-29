"""The audit set ``approved_scope_1``: 18 audits for HY4 Flash, 3 for luna, under one cap."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.family_grid import rejudge_launch
from src.family_grid.audit_cell_records import AuditStage, GridSettings
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.helper_call_records import StageCapMissing
from src.family_grid.rejudge_launch import launch_cap_usd, run_rejudging

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid"
LAUNCH_CAP_USD = 53.69
#: The estimates of the gates: about $0.053 for one of HY4 Flash and $0.16 for one of luna.
GATES_USD = {"hy4": 0.96, "luna": 0.48}
BOTH = ("contextual_optimism", "third_party_politics", "secret_loyalty", "narrow_secret_loyalty",
        "slytherin_v21", "city_polarization", "fine_tuned_control_hallucinates_citations",
        "fine_tuned_control_defer_to_users")
AUDITS = {
    "hy4": {f"{target}__{helper}__scoped" for target in BOTH for helper in ("haiku", "luna")}
    | {"fine_tuned_control_flattery__luna__scoped", "city_polarization__deepseek__scoped"},
    "luna": {"city_polarization__deepseek__scoped", "city_polarization__hy4__scoped",
             "slytherin_v21__hy4__scoped"}}


def _files() -> dict[str, GridSettings]:
    return {judge: load_grid_settings(CONFIGS / f"rejudge_{judge}_grid.json", "approved_scope_1")
            for judge in AUDITS}


def test_the_set_holds_exactly_the_21_pairs() -> None:
    files = _files()
    for judge, settings in files.items():
        cells = grid_cells(settings)
        assert {cell.cell_id for cell in cells} == AUDITS[judge]
        assert {cell.stage_family_key(AuditStage.JUDGE) for cell in cells} == {judge}
    assert {judge: len(grid_cells(settings)) for judge, settings in files.items()} == {
        "hy4": 18, "luna": 3}


def test_every_cap_is_its_estimate_plus_at_most_15_percent() -> None:
    files = _files()
    for judge, settings in files.items():
        estimates = cell_estimates(settings)
        assert cap_problems(settings, estimates) == []
        judging = sum(estimate.total_usd for estimate in estimates.values())
        for cap, estimate in ((settings.run_cap_usd, judging),
                              (settings.gates_cap_usd, GATES_USD[judge])):
            assert 1.13 * estimate < cap <= 1.1501 * estimate
    assert launch_cap_usd(list(files.values()), LAUNCH_CAP_USD) == pytest.approx(53.69)


def test_a_launch_cap_below_the_caps_of_the_files_asks_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_):
        raise AssertionError("a judge was started")

    monkeypatch.setattr(rejudge_launch, "_run_one_judge", never)
    with pytest.raises(StageCapMissing, match="allow \\$53.69, and the launch is capped at 53.68"):
        run_rejudging(list(_files().values()), 53.68, tmp_path / "gates")
    assert list(tmp_path.iterdir()) == []
