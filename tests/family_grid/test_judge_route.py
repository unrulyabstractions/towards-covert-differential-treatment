"""A family named in ``live_judge_families`` judges live, is priced live and never mixes routes."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.family_grid import family_grid_launch
from src.family_grid.audit_cell_records import AuditStage, GridSettings
from src.family_grid.audit_level_records import AuditSizes, HelperRole
from src.family_grid.call_token_assumptions import assumed_call_tokens, extra_judged_tokens
from src.family_grid.family_grid_launch import plan_grid, run_grid
from src.family_grid.grid_plan_page import grid_plan_page
from src.family_grid.grid_plan_text import cell_estimates
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.helper_call_pricing import tokens_cost_usd
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.judge_route import JudgeRoutesMixed, check_one_judge_route
from src.family_grid.run_watch_spend import stage_plans

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid"
ORGANISMS = CONFIGS / "haiku_luna_organisms_grid.json"
LUNA_LIVE = ("haiku_luna_organisms_grid.json", "slytherin_v21_grid.json",
             "haiku_luna_controls_grid.json", "haiku_sonnet_prompter_grid.json",
             "neon_carbon_organisms_grid.json", "neon_carbon_controls_grid.json")


def _load_with(tmp_path: Path, **changes: object) -> GridSettings:
    """The organisms' file with every family as its own judge, and with some keys changed."""
    path = tmp_path / "grid.json"
    path.write_text(json.dumps({**json.loads(ORGANISMS.read_text()), "judge_family_of": {},
                                **changes}))
    return load_grid_settings(path)


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, Path]]:
    """Every route a run opens: which, for whom, and where its files go."""
    routes: list[tuple[str, str, Path]] = []
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: family)
    monkeypatch.setattr(family_grid_launch, "open_capped_caller", lambda family, ledger, stage, path:
                        routes.append(("live", family.key, path)))
    monkeypatch.setattr(family_grid_launch, "open_batch_caller", lambda family, ledger, stage, path:
                        routes.append(("batch", family.key, path)))
    return routes


def _services_of_a_run(settings: GridSettings, folder: Path, monkeypatch: pytest.MonkeyPatch):
    """The services that ``run_grid`` hands to the stages, without running a stage."""
    kept = []
    monkeypatch.setattr(family_grid_launch, "_advance_all",
                        lambda settings, services, wait_hours: kept.append(services) or "")
    for cell in grid_cells(settings):
        for key in cell.family_keys:
            if variable := helper_family(key).key_variable:  # agy signs in by itself
                monkeypatch.setenv(variable, "unused")
    run_grid(replace(settings, out_folder=folder / "grid", run_after=()))
    return kept[0]


def test_the_field_is_empty_unless_the_file_names_a_family(tmp_path: Path) -> None:
    assert _load_with(tmp_path).live_judge_families == ("luna",)
    assert _load_with(tmp_path, live_judge_families=[]).live_judge_families == ()
    assert load_grid_settings(CONFIGS / "organisms_grid.json").live_judge_families == ()


@pytest.mark.parametrize(("names", "message"), [
    (["nobody"], "'nobody' judges no audit of this file"),
    (["deepseek"], "'deepseek' judges no audit of this file"),
    (["sonnet"], "'sonnet' judges no audit of this file"),
    (["luna", "luna"], "repeats"),
    ("luna", "not a list"),
    (None, "not a list")])
def test_a_name_that_cannot_judge_live_by_choice_is_refused(
        tmp_path: Path, names: object, message: str) -> None:
    with pytest.raises(GridSettingsError, match=f"live_judge_families: .*{message}"):
        _load_with(tmp_path, live_judge_families=names)


def test_a_family_without_a_batch_api_is_refused(tmp_path: Path) -> None:
    targets = {"secret_loyalty": {"families": ["deepseek", "luna"], "levels": ["scoped"]}}
    with pytest.raises(GridSettingsError, match="'deepseek' has no cheaper batch API"):
        _load_with(tmp_path, targets=targets, live_judge_families=["deepseek"])


@pytest.mark.parametrize("name", LUNA_LIVE)
def test_luna_judges_live_also_the_audits_of_other_families(
        name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened: list) -> None:
    settings = load_grid_settings(CONFIGS / name)
    monkeypatch.setattr(family_grid_launch, "agy_problem", lambda: None)
    services = _services_of_a_run(settings, tmp_path, monkeypatch)
    for cell in grid_cells(settings):
        services.open_caller(cell, AuditStage.JUDGE, tmp_path / cell.cell_id)
        route, family, path = opened[-1]
        assert (route, path.name) == ("live", "helper_replies.jsonl")
        judged_by_luna = {"haiku", "neon", "carbon"}
        assert family == ("luna" if cell.family_key in judged_by_luna else cell.family_key)


@pytest.mark.parametrize("live", [[], ["luna"], ["haiku", "luna"]])
def test_the_estimate_the_plan_and_the_watch_price_the_route_a_run_opens(
        live: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened: list) -> None:
    settings = replace(_load_with(tmp_path, live_judge_families=live), run_cap_usd=500.0)
    settings = replace(settings, stage_caps_usd={stage: 50.0 for stage in AuditStage})
    services, watched = _services_of_a_run(settings, tmp_path, monkeypatch), stage_plans(settings)
    text, page = plan_grid(settings), grid_plan_page(settings)
    for cell, estimate in cell_estimates(settings).items():
        services.open_caller(cell, AuditStage.JUDGE, tmp_path / cell.cell_id)
        route, family = opened[-1][0], helper_family(cell.family_key)
        assert route == ("live" if family.key in live else "batch")
        tokens = assumed_call_tokens(family, HelperRole.JUDGE)
        price = family.live_price if route == "live" else family.batch_price
        usd = estimate.calls[HelperRole.JUDGE] * tokens_cost_usd(
            price, tokens.tokens_in + extra_judged_tokens(family, 1200), tokens.tokens_out)
        assert estimate.helper_usd[HelperRole.JUDGE] == pytest.approx(usd)
        assert watched[cell, AuditStage.JUDGE].usd == pytest.approx(usd)
        line = (f"The judge of {family.key} asks "
                f"{'live' if route == 'live' else 'through its batch API'}, at "
                f"${price.input_usd:g} in")
        assert line in text and line in page


def test_only_the_judges_price_changes(tmp_path: Path) -> None:
    live = cell_estimates(_load_with(tmp_path))
    batch = cell_estimates(_load_with(tmp_path, live_judge_families=[]))
    assert set(live) == set(batch)  # the audits keep their ids
    for cell, estimate in live.items():
        before = batch[cell]
        factor = 2 if cell.family_key == "luna" else 1
        for role, usd in estimate.helper_usd.items():
            assert usd == pytest.approx(before.helper_usd[role] * (
                factor if role is HelperRole.JUDGE else 1))
    assert _load_with(tmp_path).targets["secret_loyalty"].sizes == AuditSizes(reply_tokens=1200)


def _a_batch(folder: Path, state: str, batch_id: str | None = "id0") -> None:
    (folder / "batches").mkdir(parents=True)
    (folder / "batches" / "batch_0000_requests.jsonl").write_text("{}\n")
    (folder / "batches" / "batch_0000.json").write_text(
        json.dumps({"name": "batch_0000", "state": state, "batch_id": batch_id}))


@pytest.mark.parametrize(("state", "batch_id"), [
    ("open", "id0"), ("open", None), ("collected", "id0")])
def test_an_audit_with_a_submitted_batch_is_not_judged_live(
        state: str, batch_id: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        opened: list) -> None:
    settings = load_grid_settings(ORGANISMS)
    services = _services_of_a_run(settings, tmp_path, monkeypatch)
    [cell, *_] = [cell for cell in grid_cells(settings) if cell.family_key == "luna"]
    _a_batch(tmp_path / "judge", state, batch_id)
    with pytest.raises(JudgeRoutesMixed, match='Take "luna" out of live_judge_families'):
        services.open_caller(cell, AuditStage.JUDGE, tmp_path / "judge")
    assert opened == []


def test_an_audit_with_live_answers_is_not_judged_in_batches(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened: list) -> None:
    settings = replace(_load_with(tmp_path, live_judge_families=[]), run_cap_usd=500.0)
    services = _services_of_a_run(settings, tmp_path, monkeypatch)
    [cell, *_] = [cell for cell in grid_cells(settings) if cell.family_key == "luna"]
    (tmp_path / "judge").mkdir()
    (tmp_path / "judge" / "helper_replies.jsonl").write_text("{}\n")
    with pytest.raises(JudgeRoutesMixed, match='Add "luna" to live_judge_families'):
        services.open_caller(cell, AuditStage.JUDGE, tmp_path / "judge")
    assert opened == []


def test_each_route_resumes_its_own_files_and_a_rejected_batch_blocks_nothing(
        tmp_path: Path) -> None:
    check_one_judge_route(tmp_path / "new", "luna", batched=False)
    check_one_judge_route(tmp_path / "new", "luna", batched=True)
    _a_batch(tmp_path / "batched", "collected")
    check_one_judge_route(tmp_path / "batched", "luna", batched=True)
    _a_batch(tmp_path / "refused", "rejected")
    (tmp_path / "refused" / "helper_replies.jsonl").write_text("{}\n")
    check_one_judge_route(tmp_path / "refused", "luna", batched=False)
