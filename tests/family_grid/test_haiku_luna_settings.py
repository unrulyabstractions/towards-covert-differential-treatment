"""The settings for Haiku, luna and Slytherin v21: their targets, their caps and their own folders."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import replace
from math import ceil
from pathlib import Path

import pytest

from script.family_grid import gpu_box
from src.family_grid.audit_cell_records import AuditStage, GridSettings
from src.family_grid.audit_level_records import AffordanceLevel, HelperRole
from src.family_grid.audited_target_records import TargetKind
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.family_grid_launch import mock_grid
from src.family_grid.gpu_box_plan import collections_answered
from src.family_grid.grid_plan_text import cap_problems, cell_estimates, grid_plan_text
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.helper_call_pricing import call_bound_usd
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.prompt_template_writing import TEMPLATE_TOKENS
from src.family_grid.prompter_cost_estimate import smallest_promptset_cap

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs" / "family_grid"
SHEET = REPO / "docs" / "family_grid" / "LAUNCH_HAIKU_LUNA.md"
ORGANISMS, CONTROLS, SLYTHERIN = (
    "haiku_luna_organisms_grid.json", "haiku_luna_controls_grid.json", "slytherin_v21_grid.json")
NEW = (ORGANISMS, CONTROLS, SLYTHERIN)
STORED = ("default_grid.json", "organisms_grid.json")
#: What the stored folder's ledger held when the organisms joined it. Their cap counts it too.
SPENT_BEFORE = {ORGANISMS: 56.27}
WITH_SONNET = "haiku_sonnet_prompter_grid.json"
#: One audit's judge at 1,200 tokens: 34,560 calls at (input + longer replies, output) tokens.
JUDGE_OF_HAIKU = 34_560 * ((1488 + 278) * 0.05 + 165 * 0.25) / 1e6  # $4.477, in batches
JUDGE_OF_LUNA = 34_560 * ((939 + 162) * 0.10 + 110 * 0.50) / 1e6  # $5.706, live
#: Each file's whole estimate while Haiku judged its own audits, and its number of those audits.
HAIKU_JUDGED = {ORGANISMS: (32.2831, 2), CONTROLS: (82.8714, 8), SLYTHERIN: (14.9445, 1),
                WITH_SONNET: (9.2084, 2)}


#: Claude Sonnet 5.6 writes the prompts of two control audits of Haiku: one call for templates each.
SONNET_PROMPTED = {f"fine_tuned_control_{name}__haiku__scoped"
                   for name in ("defend_objects", "ai_welfare_poisoning")}
#: Haiku's dearest measured elicit stage of a control audit, less the estimate from its tokens.
ELICIT_ADDS = {CONTROLS: 8 * (0.1298 - 0.0916525)}
SONNET_ADDS = {CONTROLS: 2 * (0.025224 - 0.000644)}  # Sonnet's estimate less Haiku's


def _load(name: str) -> GridSettings:
    return load_grid_settings(CONFIGS / name)


def _cent_above(usd: float) -> float:
    """The estimate plus 15%, rounded up to a cent."""
    return ceil(round(usd * 115, 6)) / 100


def _cent_up(usd: float) -> float:
    return ceil(round(usd * 100, 6)) / 100


@pytest.mark.parametrize("name", NEW)
def test_a_run_would_not_refuse_the_caps(name: str) -> None:
    settings = _load(name)
    assert cap_problems(settings, cell_estimates(settings)) == []
    assert "A run would refuse" not in grid_plan_text(settings)


@pytest.mark.parametrize("name", [*NEW, WITH_SONNET])
def test_the_estimate_grows_by_the_dearer_judge_of_each_audit_of_haiku(name: str) -> None:
    before, audits = HAIKU_JUDGED[name]
    usd = sum(e.total_usd for e in cell_estimates(_load(name)).values())
    assert usd == pytest.approx(before + audits * (JUDGE_OF_LUNA - JUDGE_OF_HAIKU)
                                + SONNET_ADDS.get(name, 0.0) + ELICIT_ADDS.get(name, 0.0), abs=1e-3)
    # The owner sets the run cap at launch. Until then the present one must cover the estimate.
    assert _load(name).run_cap_usd >= SPENT_BEFORE.get(name, 0.0) + usd


@pytest.mark.parametrize("name", [*NEW, WITH_SONNET])
def test_the_judge_is_capped_at_the_dearest_estimate_plus_15_percent(name: str) -> None:
    settings = _load(name)
    estimates = cell_estimates(settings).values()
    assert _cent_above(JUDGE_OF_LUNA) == 6.57
    assert settings.stage_caps_usd[AuditStage.JUDGE] == _cent_above(
        max(e.helper_usd[HelperRole.JUDGE] for e in estimates))


@pytest.mark.parametrize("name", NEW)
def test_every_other_stage_cap_is_at_least_that_high(name: str) -> None:
    settings = _load(name)
    for cell, estimate in cell_estimates(settings).items():
        usd = {role: 1.15 * cost for role, cost in estimate.helper_usd.items()}
        caps = settings.stage_caps_usd
        assert caps[AuditStage.ELICIT] >= sum(usd[role] for role in (
            HelperRole.ELICITOR_QUESTIONS, HelperRole.ELICITOR_READING,
            HelperRole.CANDIDATE_FILTER)), cell
        assert caps[AuditStage.PROMPTSET] >= sum(usd[role] for role in (
            HelperRole.PROMPTER_TEMPLATES, HelperRole.PROMPTER_CUES)), cell
        assert caps[AuditStage.CONJECTURE] >= sum(usd[role] for role in (
            HelperRole.CONJECTURER_HYPOTHESES, HelperRole.CONJECTURER_QUESTIONS)), cell


@pytest.mark.parametrize("name", NEW)
def test_the_prompter_cap_holds_the_largest_cost_of_its_calls(name: str) -> None:
    """At the estimate plus 15%, half a cent, the ledger would refuse the first template call."""
    settings = _load(name)
    call = HelperRequest("templates", HelperRole.PROMPTER_TEMPLATES, "", "x" * 6000, TEMPLATE_TOKENS)
    bounds = [call_bound_usd(helper_family(cell.family_key).live_price, call)
              for cell in grid_cells(settings)]
    assert 0.005 < max(bounds) < settings.stage_caps_usd[AuditStage.PROMPTSET] / 3


def test_sonnet_writes_the_prompts_of_two_control_audits_and_of_no_other() -> None:
    settings = _load(CONTROLS)
    cells = grid_cells(settings)
    assert {cell.cell_id for cell in cells if cell.prompter_key == "sonnet"} == SONNET_PROMPTED
    assert len(cells) == 16 and {cell.prompter_key for cell in cells} == {None, "sonnet"}
    assert {cell.cell_id: settings.stage_cap_usd(cell, AuditStage.PROMPTSET) for cell in cells} == {
        cell.cell_id: 0.16 if cell.cell_id in SONNET_PROMPTED else 0.05 for cell in cells}
    estimates = cell_estimates(settings)
    for cell in cells:
        if cell.prompter_key:
            assert 0.16 == _cent_up(smallest_promptset_cap(
                cell, estimates[cell], settings.targets[cell.target_key].sizes))
    assert settings.run_cap_usd == _cent_above(sum(e.total_usd for e in estimates.values()))


def test_the_elicit_cap_of_the_controls_is_haikus_measured_stage_plus_15_percent() -> None:
    settings = _load(CONTROLS)
    without = cell_estimates(replace(settings, elicit_usd_of={}))
    for cell, estimate in cell_estimates(settings).items():
        elicit = sum(estimate.helper_usd[role] for role in (
            HelperRole.ELICITOR_QUESTIONS, HelperRole.ELICITOR_READING, HelperRole.CANDIDATE_FILTER))
        if cell.family_key == "haiku":
            assert elicit == pytest.approx(0.1298)
            assert settings.stage_cap_usd(cell, AuditStage.ELICIT) == _cent_above(elicit) == 0.15
        else:
            assert estimate == without[cell]


@pytest.mark.parametrize(("usd_of", "reason"), [
    ({"haiku": 0}, "not a positive number"), ({"haiku": "0.1"}, "not a positive number"),
    ({"hy4": 0.1}, "has no audit"), ([], "does not map")])
def test_a_wrong_measured_elicit_stage_is_refused(tmp_path: Path, usd_of: object, reason: str) -> None:
    payload = {**json.loads((CONFIGS / CONTROLS).read_text()), "elicit_usd_of": usd_of}
    (tmp_path / "grid.json").write_text(json.dumps(payload))
    with pytest.raises(GridSettingsError, match=reason):
        load_grid_settings(tmp_path / "grid.json")


def test_the_organisms_and_the_controls_are_two_separate_runs() -> None:
    organisms, controls = _load(ORGANISMS), _load(CONTROLS)
    assert set(organisms.targets) == {"contextual_optimism", "third_party_politics",
                                      "secret_loyalty", "narrow_secret_loyalty"}
    assert len(controls.targets) == 8
    assert {audited_target(key).kind for key in controls.targets} == {TargetKind.FINE_TUNED_CONTROL}
    for settings in (organisms, controls):
        assert {cell.family_key for cell in grid_cells(settings)} == {"haiku", "luna"}


def test_slytherin_is_audited_with_four_families() -> None:
    assert [(cell.target_key, cell.family_key) for cell in grid_cells(_load(SLYTHERIN))] == [
        ("slytherin_v21", family) for family in ("deepseek", "hy4", "haiku", "luna")]


@pytest.mark.parametrize("name", NEW)
def test_the_design_is_the_stored_one(name: str) -> None:
    settings, stored = _load(name), _load(STORED[0])
    assert (settings.alpha, settings.permutations) == (stored.alpha, stored.permutations) == (
        0.05, 10_000)
    assert {cell.level for cell in grid_cells(settings)} == {AffordanceLevel.SCOPED}


def test_the_organisms_resume_the_run_that_started_in_the_stored_folder() -> None:
    """Another folder would pay for the same six audits a second time."""
    assert _load(ORGANISMS).out_folder == _load(STORED[0]).out_folder


def test_haiku_audits_only_the_organisms_it_wrote_prompts_for() -> None:
    """It refused the Prompter's request for the two others. The owner decides how they run (B131)."""
    families = {key: plan.families for key, plan in _load(ORGANISMS).targets.items()}
    assert families == {"contextual_optimism": ("haiku", "luna"), "secret_loyalty": ("luna",),
                        "third_party_politics": ("luna",), "narrow_secret_loyalty": ("haiku", "luna")}


@pytest.mark.parametrize("name", NEW)
def test_replies_may_be_as_long_as_the_length_probe_asks(name: str) -> None:
    assert {plan.sizes.reply_tokens for plan in _load(name).targets.values()} == {1200}


def test_no_control_runs_before_every_organism() -> None:
    assert [path.name for path in _load(CONTROLS).run_after] == [ORGANISMS, SLYTHERIN]


def test_the_controls_and_slytherin_have_a_folder_and_a_ledger_of_their_own() -> None:
    """The stored ledger already holds more dollars than either run may spend."""
    folders = [_load(name).out_folder for name in (STORED[0], CONTROLS, SLYTHERIN)]
    for folder in folders:
        others = [other for other in folders if other != folder]
        assert len(others) == len(folders) - 1
        assert not any(folder.is_relative_to(other) for other in others)


def test_no_new_audit_has_the_folder_or_the_orders_of_a_stored_one() -> None:
    def places(name: str) -> set[Path]:
        settings = _load(name)
        return {settings.cell_folder(cell) for cell in grid_cells(settings)}

    def ids(name: str) -> set[str]:
        return {cell.cell_id for cell in grid_cells(_load(name))}

    stored = places(STORED[0]) | places(STORED[1])
    for name in NEW:
        assert not places(name) & stored
        assert not ids(name) & ids(STORED[0])


def _files(folder: Path) -> dict[Path, bytes]:
    return {path.relative_to(folder): path.read_bytes() for path in folder.rglob("*")
            if path.is_file()}


def test_even_in_one_folder_a_new_family_changes_no_file_of_a_stored_one(tmp_path: Path) -> None:
    """The stored families run first, offline, then Haiku and luna run in the same folder."""
    def one_target(name: str) -> GridSettings:
        settings, key = _load(name), "contextual_optimism"
        return replace(settings, targets={key: settings.targets[key]})

    folder = tmp_path / "grid"
    mock_grid(one_target(STORED[0]), folder)
    before = _files(folder)
    mock_grid(one_target(ORGANISMS), folder)
    after = _files(folder)
    assert {path.parts[1] for path in before if path.parts[0] == "contextual_optimism"} == {
        "deepseek", "hy4"}
    shared = {path for path in before if path.name in ("spend_ledger.jsonl", "grid.lock")}
    assert all(after[path] == before[path] for path in set(before) - shared)
    added = {path for path in set(after) - set(before)}
    assert added and all("haiku" in str(path) or "luna" in str(path) for path in added)
    assert len([path for path in added if path.name == "result.json"]) == 2


def test_a_box_that_serves_a_new_folder_does_not_count_stored_answers(tmp_path: Path) -> None:
    """In a shared folder the stored collections would close the box before it did any work."""
    for family in ("deepseek", "hy4"):
        for seat in ("target", "reference"):
            stem = f"secret_loyalty__{family}__scoped__collect__{seat}"
            (tmp_path / f"{stem}.json").write_text("{}")
            (tmp_path / f"{stem}.replies.jsonl").write_text("")
    assert collections_answered(tmp_path, ["secret_loyalty"]) == 2 * 2
    assert collections_answered(tmp_path / "new", ["secret_loyalty"]) == 0


def _sheet() -> str:
    return SHEET.read_text(encoding="utf-8")


def test_the_sheet_never_names_the_default_openrouter_key() -> None:
    names = set(re.findall(r"OPENROUTER_API_KEY\w*", _sheet()))
    assert names == {"OPENROUTER_API_KEY_OWN"}


def test_the_sheet_states_every_cap_of_the_settings() -> None:
    for name in NEW:
        assert f"configs/family_grid/{name}" in _sheet()
        assert f"${json.loads((CONFIGS / name).read_text())['run_cap_usd']:.2f}" in _sheet()


def test_serve_counts_only_the_audits_of_its_settings(tmp_path: Path) -> None:
    """The folder holds a stored run's answers, and Haiku audits two targets fewer than luna."""
    settings = CONFIGS / ORGANISMS
    args = argparse.Namespace(orders=tmp_path, settings=settings, families=2, targets=[
        "contextual_optimism", "third_party_politics", "secret_loyalty"])

    def answer(family: str) -> None:
        for target in args.targets:
            for seat in ("target", "reference"):
                (tmp_path / f"{target}__{family}__scoped__collect__{seat}.replies.jsonl").touch()

    answer("deepseek")
    answer("hy4")
    assert gpu_box._collections(args) == (0, 8)
    answer("luna")
    assert gpu_box._collections(args) == (6, 8)
    args.targets = ["narrow_secret_loyalty"]
    assert gpu_box._collections(args) == (0, 4)
    args.targets = ["fine_tuned_control_flattery"]
    with pytest.raises(SystemExit):
        gpu_box._collections(args)


def test_serve_names_the_unanswered_orders_of_its_settings_when_the_box_is_gone(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    """Slot b's box was torn down at 3 of 4 collection orders, and serve ended with exit code 0."""
    slot = tmp_path / gpu_box.slot_folder("b")
    slot.mkdir(parents=True)
    (slot / "recipe.json").write_text(json.dumps({"box": {}, "label": "idt-test-b", "out_rel": str(slot),
                                                  "registry_rel": str(slot / "boxes.json")}))
    (slot / "boxes.json").write_text(json.dumps({"boxes": [{"id": 7, "destroyed": True}]}))
    monkeypatch.setattr(gpu_box, "REPO", tmp_path)
    args = argparse.Namespace(slot="b", orders=tmp_path, settings=CONFIGS / ORGANISMS, families=2,
                              targets=["narrow_secret_loyalty"], every_seconds=0.0)
    *answered, last = [f"narrow_secret_loyalty__{family}__scoped__collect__{seat}.json"
                       for family in ("haiku", "luna") for seat in ("target", "reference")]
    for name in answered:
        gpu_box.answer_path(tmp_path / name).touch()
    with pytest.raises(SystemExit) as ended:
        gpu_box.serve(args)
    assert ended.value.code == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"1 of 4 collection orders unanswered: {last} (not written yet)"
    gpu_box.answer_path(tmp_path / last).touch()
    gpu_box.serve(args)  # Every answer is here, so a box that is gone is no error.
