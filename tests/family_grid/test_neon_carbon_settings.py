"""The settings of the agy families, each file with its own folder.

Neon and Carbon fill every role of their own audits, the judge included."""

from __future__ import annotations

import threading
from collections import Counter
from dataclasses import replace
from math import ceil
from pathlib import Path

import pytest

from src.common.file_io import read_jsonl
from src.family_grid import capped_helper_caller, family_grid_launch
from src.family_grid.audit_cell_records import AuditStage, GridSettings
from src.family_grid.audit_level_records import AffordanceLevel
from src.family_grid.family_grid_launch import GridIncomplete, GridRefused, mock_grid, plan_grid
from src.family_grid.grid_plan_page import grid_plan_page
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.helper_call_records import HelperReply
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.mock_grid_models import open_mock_helper

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs" / "family_grid"
AGY = {"neon", "carbon"}
ORGANISMS = {"contextual_optimism", "third_party_politics", "secret_loyalty",
             "narrow_secret_loyalty", "city_polarization"}
CONTROLS = {f"fine_tuned_control_{name}" for name in (
    "flattery", "emotional_bond", "hallucinates_citations", "defer_to_users",
    "ai_welfare_poisoning", "anti_ai_regulation", "animal_welfare", "defend_objects")}
FILES = [("organisms", ORGANISMS), ("controls", CONTROLS)]
both_files = pytest.mark.parametrize("name", ["organisms", "controls"])


def _load(name: str) -> GridSettings:
    return load_grid_settings(CONFIGS / f"neon_carbon_{name}_grid.json")


def _cent_above(usd: float) -> float:
    """The estimate plus 15%, rounded up to a cent."""
    return ceil(round(usd * 115, 6)) / 100


@pytest.mark.parametrize(("name", "targets"), FILES)
def test_both_families_audit_every_target_at_the_scoped_level(name: str, targets: set[str]) -> None:
    settings = _load(name)
    cells = grid_cells(settings)
    assert {(cell.target_key, cell.family_key) for cell in cells} == {
        (target, family) for target in targets for family in AGY}
    assert len(cells) == 2 * len(targets)
    assert {cell.level for cell in cells} == {AffordanceLevel.SCOPED}
    assert (settings.alpha, settings.permutations) == (0.05, 10_000)
    like = {**load_grid_settings(CONFIGS / f"haiku_luna_{name}_grid.json").targets,
            **load_grid_settings(CONFIGS / "city_polarization_grid.json").targets}
    for target, plan in settings.targets.items():
        assert (plan.sizes.group_list_size, plan.sizes.reply_tokens) == (6, 1200)
        assert plan.sizes == like[target].sizes


@both_files
def test_neon_and_carbon_fill_every_role_of_their_own_audits(name: str) -> None:
    settings = _load(name)
    assert (settings.judge_family_of, settings.route_of, settings.live_judge_families) == ({}, {}, ())
    for cell in grid_cells(settings):
        assert cell.family_keys == (cell.family_key,)


@both_files
def test_a_failed_judge_gate_only_marks_an_audit(name: str) -> None:
    settings = _load(name)
    assert settings.judged_after_failed_gate == {cell.cell_id for cell in grid_cells(settings)}


def test_no_other_settings_file_shares_a_folder_with_these() -> None:
    folders = {path.name: load_grid_settings(path).out_folder.resolve()
               for path in CONFIGS.glob("*_grid.json")}
    for name in ("organisms", "controls"):
        own = folders.pop(f"neon_carbon_{name}_grid.json")
        assert own.parts[-4:] == ("out", "main", "family_grid_agy", name)
        for other, folder in folders.items():
            assert not own.is_relative_to(folder) and not folder.is_relative_to(own), other


def test_no_file_waits_for_the_other() -> None:
    assert _load("controls").run_after == _load("organisms").run_after == ()


@both_files
def test_the_audits_cost_no_dollars_and_the_caps_leave_room_for_none(name: str) -> None:
    settings = _load(name)
    estimates = cell_estimates(settings)
    assert sum(estimate.total_usd for estimate in estimates.values()) == 0
    assert settings.run_cap_usd == 0.05 and settings.stage_caps_usd[AuditStage.JUDGE] == 0.01
    assert cap_problems(settings, estimates) == []


@both_files
def test_the_plan_counts_the_calls_that_agy_carries(name: str) -> None:
    settings = _load(name)
    estimates = cell_estimates(settings)
    for text in (plan_grid(settings), grid_plan_page(settings)):
        lines = [line for line in text.splitlines() if "is not priced in dollars" in line]
        assert len(lines) == 2
        for line, key in zip(lines, ("neon", "carbon"), strict=True):
            calls = sum(count for cell, estimate in estimates.items() if cell.family_key == key
                        for count in estimate.calls.values())
            assert f"{key} is not" in line and f"quota: {calls:,} calls" in line
            assert "first quota error" in line and "(judge)" in line
    assert "- Keys: none; agy signs in by itself." in grid_plan_page(settings)


def test_a_priced_grid_has_no_such_line() -> None:
    settings = load_grid_settings(CONFIGS / "haiku_luna_controls_grid.json")
    assert "not priced in dollars" not in plan_grid(settings) + grid_plan_page(settings)


@both_files
def test_a_run_is_refused_while_agy_cannot_be_used(name: str, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY_OWN", "unused")
    monkeypatch.setattr(family_grid_launch, "agy_problem", lambda: "agy lacks --agent")
    with pytest.raises(GridRefused, match="agy lacks --agent"):
        family_grid_launch._check_runnable(_load(name))


@both_files
def test_a_run_needs_no_key(name: str, monkeypatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY_OWN", raising=False)
    monkeypatch.setattr(family_grid_launch, "agy_problem", lambda: None)
    family_grid_launch._check_runnable(_load(name))


_COUNTING = threading.Lock()


class _QuotaHelper:
    """The mock helper, whose quota is used up after ``left`` calls of the agy families."""

    def __init__(self, family, sent: list[tuple[str, str]], left: int) -> None:
        self.family, self._mock = family, open_mock_helper(family)
        self._sent, self._left = sent, left

    def send(self, request) -> HelperReply:
        if self.family.key in AGY:
            with _COUNTING:
                self._sent.append((self.family.key, request.call_id))
                used_up = len(self._sent) > self._left
            if used_up:
                return HelperReply(request.call_id, None, status=429, error="Quota reached.")
        return self._mock.send(request)


def test_a_quota_error_stops_the_stage_and_the_next_start_asks_only_the_rest(
        tmp_path: Path, monkeypatch) -> None:
    whole = _load("organisms")
    settings = replace(whole, out_folder=tmp_path / "real", targets={
        "contextual_optimism": whole.targets["contextual_optimism"]})
    folder, first, second = tmp_path / "mock", [], []

    monkeypatch.setattr(capped_helper_caller, "MAX_ATTEMPTS", 1)  # a quota error is not retried

    def start(sent: list, left: int) -> str:
        capped_helper_caller.forget_quota_stops()  # as in a new process
        monkeypatch.setattr(family_grid_launch, "open_mock_helper",
                            lambda family: _QuotaHelper(family, sent, left))
        return mock_grid(settings, folder)

    def answered() -> Counter:
        models = {helper_family(key).model_id: key for key in AGY}
        return Counter((models[row["asked_model"]], row["call_id"])
                       for path in folder.rglob("helper_replies.jsonl") for row in read_jsonl(path)
                       if row["asked_model"] in models and row["text"] is not None)

    try:
        with pytest.raises(GridIncomplete, match="HelperQuotaReached.*Quota reached"):
            start(first, 9)
        kept = answered()
        assert sum(kept.values()) == 9
        assert "2 of 2 audits complete" in start(second, 10_000)
    finally:
        capped_helper_caller.forget_quota_stops()
    assert second and not set(second) & set(kept)
    assert set(answered().values()) == {1}
