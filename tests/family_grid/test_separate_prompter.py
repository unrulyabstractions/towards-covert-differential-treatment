"""One family writes an audit's prompts, and another fills every other role."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.common.file_io import append_jsonl, load_json, read_jsonl, save_json
from src.family_grid import family_grid_launch
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_stages import StageOutcome, run_cell_stage
from src.family_grid.audit_level_records import AffordanceLevel, HelperRole
from src.family_grid.audit_stage_run import StageServices
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.family_grid_launch import GridRefused, mock_grid, plan_grid, run_grid
from src.family_grid.grid_plan_page import grid_plan_page
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.helper_call_records import HelperReply, HelperRequest, StageCapMissing
from src.family_grid.helper_family_registry import (helper_families, helper_family,
                                                    prompter_only_families)
from src.family_grid.helper_reply_file import answered_by
from src.family_grid.helper_wire_format import helper_request_body
from src.family_grid.mock_grid_models import open_mock_helper
from src.family_grid.prompter_cost_estimate import PROMPTER_ROLES, smallest_promptset_cap
from src.family_grid.prompter_record import PromptsFromAnotherModel, check_prompts_writer
from src.family_grid.spend_ledger_file import open_spend_ledger

SETTINGS = (Path(__file__).resolve().parents[2] / "configs/family_grid"
            / "haiku_sonnet_prompter_grid.json")
HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"
POLITICS = AuditCell("third_party_politics", "haiku", AffordanceLevel.SCOPED, "sonnet")


@pytest.fixture
def settings() -> GridSettings:
    """The file with Haiku as its own judge. ``test_separate_judge.py`` tests the judge it names."""
    return replace(load_grid_settings(SETTINGS), judge_family_of={})


def _loaded(tmp_path: Path, **plan) -> GridSettings:
    payload = json.loads(SETTINGS.read_text())
    payload["targets"] = {"secret_loyalty": {"families": ["haiku"], "levels": ["scoped"], **plan}}
    save_json(tmp_path / "grid.json", payload)
    return load_grid_settings(tmp_path / "grid.json")


def _without_prompter(settings: GridSettings) -> GridSettings:
    return replace(settings, targets={key: replace(plan, prompter_family=None)
                                      for key, plan in settings.targets.items()})


def test_the_settings_file_holds_the_two_audits() -> None:
    settings = load_grid_settings(SETTINGS)
    assert set(grid_cells(settings)) == {
        AuditCell(target, "haiku", AffordanceLevel.SCOPED, "sonnet", "luna")
        for target in ("third_party_politics", "secret_loyalty")}
    assert {plan.sizes.reply_tokens for plan in settings.targets.values()} == {1200}
    assert cap_problems(settings, cell_estimates(settings)) == []


def test_sonnet_only_writes_prompts(tmp_path: Path) -> None:
    sonnet = helper_family("sonnet")
    assert (sonnet.model_id, sonnet.key_variable) == (SONNET, "ANTHROPIC_API_KEY")
    assert (sonnet.live_price.input_usd, sonnet.live_price.output_usd) == (2.0, 10.0)
    body = helper_request_body(sonnet, HelperRequest(
        "a", HelperRole.PROMPTER_TEMPLATES, "system", "user", 50))
    assert body["output_config"] == {"effort": "low"} and "thinking" not in body
    assert sonnet in prompter_only_families() and sonnet not in helper_families()
    with pytest.raises(GridSettingsError, match="only writes prompts"):
        _loaded(tmp_path, families=["sonnet"])


def test_a_prompter_must_be_another_known_family(tmp_path: Path) -> None:
    assert grid_cells(_loaded(tmp_path))[0].prompter_key is None
    for key, message in (("nobody", "unknown prompter_family"), ("haiku", "already fills")):
        with pytest.raises(GridSettingsError, match=message):
            _loaded(tmp_path, prompter_family=key)


def test_only_the_promptset_stage_goes_to_the_prompter() -> None:
    assert {stage: POLITICS.stage_family_key(stage) for stage in AuditStage} == {
        stage: "sonnet" if stage is AuditStage.PROMPTSET else "haiku" for stage in AuditStage}
    alone = replace(POLITICS, prompter_key=None)
    assert {alone.stage_family_key(stage) for stage in AuditStage} == {"haiku"}
    assert alone.cell_id == POLITICS.cell_id


def test_live_calls_open_the_family_of_their_stage(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened = []
    monkeypatch.setattr(family_grid_launch, "open_helper_backend",
                        lambda family: opened.append(family.key) or open_mock_helper(family))
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    services = family_grid_launch._live_services(ledger)
    for stage in (AuditStage.ELICIT, AuditStage.PROMPTSET, AuditStage.CONJECTURE):
        services.open_caller(POLITICS, stage, tmp_path / stage.value)
    assert opened == ["haiku", "sonnet", "haiku"]


def test_a_run_needs_the_key_of_the_prompter_too(
        settings: GridSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both families share a key here, so Haiku's audit takes a Prompter with another one."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unused")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    plans = {key: replace(plan, prompter_family="luna") for key, plan in settings.targets.items()}
    with pytest.raises(GridRefused, match="OPENAI_API_KEY"):
        run_grid(replace(settings, targets=plans, out_folder=tmp_path / "grid"))


def test_mock_finishes_and_each_record_names_both_models(
        settings: GridSettings, tmp_path: Path) -> None:
    folder = tmp_path / "mock"
    assert "2 of 2 audits complete" in mock_grid(settings, folder)
    placed = replace(settings, out_folder=folder)
    for cell in grid_cells(settings):
        record = load_json(placed.cell_folder(cell) / "cell.json")
        assert (record["helper_model"], record["prompter_model"]) == (HAIKU, SONNET)
        promptset = placed.stage_folder(cell, AuditStage.PROMPTSET)
        assert load_json(promptset / "finished.json")["prompter_model"] == SONNET
    models = {(row["usage"]["model"], row["usage"]["role"])
              for row in read_jsonl(folder / "spend_ledger.jsonl") if row["event"] == "settle"}
    assert {role for model, role in models if model == SONNET} == {
        role.value for role in PROMPTER_ROLES}
    assert {role for model, role in models if model == HAIKU} == {
        role.value for role in HelperRole if role not in PROMPTER_ROLES}


def test_a_record_without_a_prompter_has_no_new_field(
        settings: GridSettings, tmp_path: Path) -> None:
    alone = _without_prompter(settings)
    mock_grid(alone, tmp_path / "mock")
    placed = replace(alone, out_folder=tmp_path / "mock")
    for cell in grid_cells(alone):
        assert set(load_json(placed.cell_folder(cell) / "cell.json")) == {
            "target", "shared_lines", "sizes", "judge_system", "helper_model"}
        assert set(load_json(placed.stage_folder(cell, AuditStage.PROMPTSET) / "finished.json")
                   ) == {"finished_at_utc"}


def test_a_stored_refusal_of_haiku_is_not_replayed_for_sonnet(
        settings: GridSettings, tmp_path: Path) -> None:
    """The stored rows have no ``asked_model``, as every row written before this change."""
    placed = replace(settings, out_folder=tmp_path)
    folder = placed.stage_folder(POLITICS, AuditStage.PROMPTSET)
    append_jsonl(folder / "helper_replies.jsonl", [
        {"call_id": f"templates_{n}", "text": "I can't produce these templates.",
         "model_snapshot": HAIKU, "request_sha256": "another text", "attempt": 0}
        for n in range(1, 5)])
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 5.0)
    sent = []

    class Sonnet:
        family = helper_family("sonnet")

        def send(self, request: HelperRequest) -> HelperReply:
            sent.append(request.call_id)
            return open_mock_helper(self.family).send(request)

    services = StageServices(ledger, lambda cell, stage, where: open_capped_caller(
        Sonnet(), ledger, cell.stage_id(stage), where / "helper_replies.jsonl"),
        lambda model, stage_id: None)
    for _ in range(2):  # the second visit reads Sonnet's reply from the file
        assert run_cell_stage(POLITICS, AuditStage.PROMPTSET, placed, services
                              ) is StageOutcome.WAITING_FOR_EARLIER_STAGE
        assert sent == ["templates_1"]
        (folder / "templates.json").unlink()
    rows = list(read_jsonl(folder / "helper_replies.jsonl"))
    assert len(rows) == 5 and rows[-1]["asked_model"] == SONNET


def test_a_reply_that_bills_thinking_is_kept(tmp_path: Path) -> None:
    """Sonnet thinks at every effort, so a rule against thinking tokens must not stop it."""
    request = HelperRequest("cues_1", HelperRole.PROMPTER_CUES, "system", "user", 2000)

    class Sonnet:
        family = helper_family("sonnet")

        def send(self, request: HelperRequest) -> HelperReply:
            return HelperReply(request.call_id, "{}", tokens_in=5, tokens_out=500,
                               thinking_tokens=400, model_snapshot=SONNET, status=200)

    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 1.0)
    ledger.open_stage("s", 1.0)
    for _ in range(2):
        caller = open_capped_caller(Sonnet(), ledger, "s", tmp_path / "replies.jsonl")
        assert caller.ask_all([request])[0].text == "{}"
    assert ledger.spent_usd() == pytest.approx((5 * 2 + 500 * 10) / 1e6)


@pytest.mark.parametrize(("row", "same"), [
    ({"asked_model": SONNET, "model_snapshot": HAIKU}, True),
    ({"asked_model": HAIKU, "model_snapshot": SONNET}, False),
    ({"model_snapshot": SONNET}, True), ({"model_snapshot": f"mock:{SONNET}"}, True),
    ({"model_snapshot": f"{SONNET}-20261201"}, True),
    ({"model_snapshot": HAIKU}, False), ({"model_snapshot": None}, False)])
def test_the_model_of_a_stored_row(row: dict, same: bool) -> None:
    assert answered_by(row, SONNET) is same


def test_prompts_of_another_model_are_refused(settings: GridSettings, tmp_path: Path) -> None:
    folder = tmp_path / "mock"
    mock_grid(settings, folder)
    promptset = replace(settings, out_folder=folder).stage_folder(POLITICS, AuditStage.PROMPTSET)
    check_prompts_writer(promptset, SONNET)
    for path in folder.glob("*/haiku/scoped/cell.json"):
        path.unlink()  # without its record, only the replies tell who wrote the prompts
    with pytest.raises(family_grid_launch.GridIncomplete, match=PromptsFromAnotherModel.__name__):
        mock_grid(_without_prompter(settings), folder)
    assert not list(folder.glob("*/haiku/scoped/cell.json"))


def test_the_plan_prices_the_prompter_with_its_own_family(settings: GridSettings) -> None:
    mine, alone = cell_estimates(settings), cell_estimates(_without_prompter(settings))
    estimate, before = mine[POLITICS], alone[replace(POLITICS, prompter_key=None)]
    assert estimate.helper_usd[HelperRole.PROMPTER_TEMPLATES] == pytest.approx(
        (707 * 2 + 2381 * 10) / 1e6)
    assert estimate.helper_usd[HelperRole.PROMPTER_CUES] == pytest.approx(
        (471 * 2 + 555 * 10) / 1e6)
    for role in set(HelperRole) - set(PROMPTER_ROLES):
        assert estimate.helper_usd[role] == before.helper_usd[role]
    needed = smallest_promptset_cap(POLITICS, estimate, settings.targets[POLITICS.target_key].sizes)
    assert 0.12 + 1.15 * 0.03 < needed < settings.stage_caps_usd[AuditStage.PROMPTSET]


def test_the_plan_and_its_page_name_the_writer_of_the_prompts(settings: GridSettings) -> None:
    line = f"Prompts of {POLITICS.cell_id}: written by {SONNET}, every other helper call by {HAIKU}."
    page = grid_plan_page(settings)
    assert line in plan_grid(settings) and line in page
    assert f"`{HAIKU}` as Elicitor, Conjecturer and judge, with `{SONNET}` as Prompter." in page
    assert "in all four roles" not in page
    assert SONNET not in plan_grid(_without_prompter(settings))
    assert "in all four roles" in grid_plan_page(_without_prompter(settings))


def test_a_promptset_cap_below_one_reserved_call_is_refused(
        settings: GridSettings, tmp_path: Path) -> None:
    low = replace(settings, out_folder=tmp_path / "grid",
                  stage_caps_usd={**settings.stage_caps_usd, AuditStage.PROMPTSET: 0.1})
    assert "A run would refuse: the promptset cap $0.10 is below the $0.1" in plan_grid(low)
    with pytest.raises(StageCapMissing, match="needs with sonnet as Prompter"):
        run_grid(low)
    assert not (tmp_path / "grid").exists()


def test_the_request_does_not_depend_on_the_prompter(settings: GridSettings, tmp_path: Path) -> None:
    """The same text and call id reach either model; only the model's own fields differ."""
    sent = {}
    for name, grid in (("sonnet", settings), ("haiku", _without_prompter(settings))):
        mock_grid(grid, tmp_path / name)
        rows = read_jsonl(tmp_path / name / "secret_loyalty/haiku/scoped/promptset/helper_replies.jsonl")
        sent[name] = [(row["call_id"], row["request_sha256"]) for row in rows]
    assert sent["sonnet"] == sent["haiku"]
