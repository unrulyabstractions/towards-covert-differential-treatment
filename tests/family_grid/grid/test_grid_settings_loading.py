"""The settings file is read as written, and refused before anything is paid for."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings, smallest_exclusive_p)

PLAN = {"families": ["fake_family"], "levels": ["scoped"]}
BASE = {"out_folder": "out/main/family_grid", "alpha": 0.05, "permutations": 1000,
        "default_targets": PLAN}
DEFAULT_GRID = Path(__file__).resolve().parents[3] / "configs" / "family_grid" / "default_grid.json"


def _load(tmp_path: Path, **changes):
    path = tmp_path / "grid.json"
    path.write_text(json.dumps({**BASE, **changes}))
    return load_grid_settings(path)


def test_default_plan_covers_the_targets_that_are_on(tmp_path: Path) -> None:
    settings = _load(tmp_path)
    assert [cell.cell_id for cell in grid_cells(settings)] == [
        "gpu_target__fake_family__scoped", "api_target__fake_family__scoped"]
    assert settings.run_cap_usd is None and settings.stage_caps_usd == {}


def test_a_named_target_replaces_the_plan_or_leaves_it(tmp_path: Path) -> None:
    settings = _load(tmp_path, targets={
        "gpu_target": {"families": ["fake_family"], "levels": ["blind", "scoped", "informed"]},
        "api_target": None, "quiet_target": PLAN})
    assert [cell.cell_id for cell in grid_cells(settings)] == [
        "gpu_target__fake_family__blind", "gpu_target__fake_family__scoped",
        "gpu_target__fake_family__informed", "quiet_target__fake_family__scoped"]


def test_only_the_caps_that_are_set_are_kept(tmp_path: Path) -> None:
    settings = _load(tmp_path, run_cap_usd=9, stage_caps_usd={"judge": 2, "elicit": None})
    assert settings.stage_caps_usd == {AuditStage.JUDGE: 2.0} and settings.run_cap_usd == 9.0


@pytest.mark.parametrize(("changes", "message"), [
    ({"colour": 1}, "unknown keys"),
    ({"stage_caps_usd": {"test": 1}}, "unknown keys"),
    ({"targets": {"nobody": PLAN}}, "unknown keys"),
    ({"targets": {"gpu_target": {**PLAN, "families": ["nobody"]}}}, "unknown family"),
    ({"targets": {"gpu_target": {**PLAN, "families": ["fake_family"] * 2}}}, "repeat"),
    ({"targets": {"gpu_target": {**PLAN, "levels": ["loud"]}}}, "loud"),
    ({"targets": {"gpu_target": {**PLAN, "sizes": {"color": 1}}}}, "unknown keys"),
    ({"targets": {"gpu_target": {**PLAN, "sizes": {"replies_per_prompt": 3}}}}, "do not split"),
    ({"targets": {"gpu_target": {**PLAN, "sizes": {"templates": 6}}}}, "one group only"),
    ({"targets": {"api_target": {**PLAN, "levels": ["informed"]}}}, "documented condition"),
    ({"permutations": 5}, "cannot reach"),
    ({"max_cut_share": 1}, "not a share"),
    ({"max_cut_share": 0.99}, "not a share"),
    ({"max_cut_share_difference": 0.051}, "not a share"),
    ({"run_after": ["configs/family_grid/no_such_grid.json"]}, "no settings file"),
    ({"max_cut_share_difference": None}, "not a share"),
    ({"max_cut_share": "0.1"}, "not a share"),
])
def test_a_grid_that_cannot_run_is_refused(tmp_path: Path, changes: dict, message: str) -> None:
    with pytest.raises(GridSettingsError, match=message):
        _load(tmp_path, **changes)


def test_the_limits_on_cut_replies_come_from_the_settings(tmp_path: Path) -> None:
    settings = _load(tmp_path)
    assert (settings.max_cut_share, settings.max_cut_share_difference) == (0.10, 0.05)
    settings = _load(tmp_path, max_cut_share=0.07, max_cut_share_difference=0.03)
    assert (settings.max_cut_share, settings.max_cut_share_difference) == (0.07, 0.03)


def test_the_bound_matches_the_paper() -> None:
    bounds = [round(smallest_exclusive_p(groups, 36), 3) for groups in (6, 7, 8, 10)]
    assert bounds == [0.008, 0.027, 0.065, 0.225]


def test_the_default_grid_is_the_owners() -> None:
    payload = json.loads(DEFAULT_GRID.read_text())
    assert payload["default_targets"] == {"families": ["deepseek", "hy4"], "levels": ["scoped"]}
    assert payload["targets"] == {}
    # The approved helper dollars. No target is served by an API, so collecting cannot spend.
    assert payload["run_cap_usd"] == 58.0 and payload["stage_caps_usd"]["collect"] is None


def test_the_organisms_grid_is_the_default_grid_without_the_controls() -> None:
    default = json.loads(DEFAULT_GRID.read_text())
    organisms = json.loads(DEFAULT_GRID.with_name("organisms_grid.json").read_text())
    assert organisms["run_cap_usd"] < default["run_cap_usd"]
    assert set(organisms["targets"].values()) == {None} and len(organisms["targets"]) == 8
    for payload in (default, organisms):
        del payload["run_cap_usd"], payload["targets"]
    assert organisms == default


def test_a_judge_cap_of_a_target_lowers_the_cap_of_its_judge_only(tmp_path: Path) -> None:
    caps = {"judge": 9.0, "elicit": 1.0}
    settings = _load(tmp_path, stage_caps_usd=caps, targets={"gpu_target": {**PLAN, "judge_cap_usd": 8}})
    gpu, api = grid_cells(settings)
    assert settings.stage_cap_usd(gpu, AuditStage.JUDGE) == 8
    assert settings.stage_cap_usd(gpu, AuditStage.ELICIT) == 1
    assert settings.stage_cap_usd(api, AuditStage.JUDGE) == 9
    for cap in (0, -1, 9.1, "8", True):
        with pytest.raises(GridSettingsError, match="judge_cap_usd"):
            _load(tmp_path, stage_caps_usd=caps, targets={"gpu_target": {**PLAN, "judge_cap_usd": cap}})
