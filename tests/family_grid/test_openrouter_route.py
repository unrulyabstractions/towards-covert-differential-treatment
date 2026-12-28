"""luna, Haiku and Sonnet on OpenRouter: what is sent, what is recorded, and what a change keeps."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.common.file_io import read_jsonl, save_json
from src.family_grid import family_grid_launch
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_level_records import AffordanceLevel, HelperRole
from src.family_grid.audit_stage_run import StageRun, StageServices
from src.family_grid.audit_cell_stages import StageOutcome, cell_file_text, run_cell_stage
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.family_grid_launch import mock_grid, plan_grid
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.helper_call_records import HelperReply, HelperRequest
from src.family_grid.helper_family_registry import helper_families, helper_family
from src.family_grid.helper_provider_routes import family_on_route, model_ids_of, route_name
from src.family_grid.helper_wire_format import helper_request_body
from src.family_grid.judge_gate_record import gate_records, judge_inputs_sha256
from src.family_grid.judge_record import check_judge_keeps_its_route, check_stored_judge
from src.family_grid.judge_route import JudgeRoutesMixed
from src.family_grid.pilot_fact_checks import PilotReplies, check_family_facts
from src.family_grid.prompter_record import check_prompts_writer
from src.family_grid.spend_ledger_file import open_spend_ledger

CONTROLS = (Path(__file__).resolve().parents[2] / "configs" / "family_grid"
            / "haiku_luna_controls_grid.json")
ROUTED = {key: "openrouter" for key in ("luna", "haiku", "sonnet")}
MODELS = {"luna": "openai/gpt-6-luna", "haiku": "anthropic/claude-haiku-5.5",
          "sonnet": "anthropic/claude-sonnet-5.6"}
CELL = AuditCell("fine_tuned_control_flattery", "haiku", AffordanceLevel.SCOPED, None, "luna")
ASKED = HelperRequest("c1", HelperRole.JUDGE, "Be brief.", "Hi", 50)


def _settings(tmp_path: Path, route_of: object) -> GridSettings:
    path = tmp_path / "grid.json"
    path.write_text(json.dumps({**json.loads(CONTROLS.read_text()), "route_of": route_of}))
    return load_grid_settings(path)


class _Backend:
    """Counts what it is asked and answers as the family's route does."""

    def __init__(self, family) -> None:
        self.family, self.sent = family, []

    def send(self, request: HelperRequest) -> HelperReply:
        self.sent.append(request.call_id)
        return HelperReply(request.call_id, "Yes", 10, 1, 0, "stop", self.family.model_id,
                           "OpenAI", 200, billed_usd=1.5e-06)


def _ask(folder: Path, route: str, *requests: HelperRequest) -> list[str]:
    ledger = open_spend_ledger(folder / "ledger.jsonl", 1.0)
    ledger.open_stage("s", 1.0)
    backend = _Backend(family_on_route("luna", route))
    open_capped_caller(backend, ledger, "s", folder / "helper_replies.jsonl").ask_all(requests)
    return backend.sent


@pytest.mark.parametrize("key", ROUTED)
def test_the_route_asks_the_same_model_of_its_maker_only(key: str) -> None:
    direct, routed = helper_family(key), family_on_route(key, "openrouter")
    assert (route_name(direct), route_name(routed)) == ("direct", "openrouter")
    assert (routed.key, routed.live_price, routed.max_concurrency) == (
        key, direct.live_price, direct.max_concurrency)
    assert routed.key_variable == "OPENROUTER_API_KEY_OWN" and routed.batch_price is None
    body = helper_request_body(routed, ASKED)
    price = {"prompt": direct.live_price.input_usd, "completion": direct.live_price.output_usd}
    assert body == {
        "model": MODELS[key], "max_tokens": 50,
        "messages": [{"role": routed.instruction_role, "content": "Be brief."},
                     {"role": "user", "content": "Hi"}],
        "reasoning": {"effort": "low" if key == "sonnet" else "none"},
        "provider": {"only": [MODELS[key].split("/")[0]], "allow_fallbacks": False,
                     "require_parameters": True, "max_price": price},
        **({"prompt_cache_options": {"mode": "explicit"}} if key == "luna" else {})}
    assert routed.thinking_is_off == (key != "sonnet")


def test_the_other_families_keep_the_one_route_they_have() -> None:
    for family in helper_families():
        assert family_on_route(family.key, route_name(family)) is family
    with pytest.raises(KeyError, match="'neon' has no route 'openrouter'"):
        family_on_route("neon", "openrouter")
    assert model_ids_of(helper_family("hy4")) == ("tencent/hy4-flash",)


@pytest.mark.parametrize(("routes", "message"), [
    ({"nobody": "openrouter"}, "unknown helper family"), ({"luna": "azure"}, "no route 'azure'"),
    ({"neon": "openrouter"}, "no route"), (["luna"], "does not map"), ({"luna": None}, "no route")])
def test_a_route_that_does_not_exist_is_refused(tmp_path: Path, routes, message: str) -> None:
    with pytest.raises(GridSettingsError, match=message):
        _settings(tmp_path, routes)


def test_the_plan_names_the_routes_and_costs_the_same(tmp_path: Path) -> None:
    # The controls file names routes since 2026-12-28, so the plan before is the file without them.
    before, after = plan_grid(_settings(tmp_path, {})), plan_grid(_settings(tmp_path, ROUTED))
    assert ("luna is asked on the openrouter route as openai/gpt-6-luna, with the key in "
            "OPENROUTER_API_KEY_OWN.") in after
    assert "would refuse" not in after and "openrouter" not in before
    assert set(before.splitlines()) - set(after.splitlines()) == {
        line for line in before.splitlines() if line.startswith("Unverified")}


def test_a_run_needs_only_the_key_of_its_route(tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY_OWN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(family_grid_launch.GridRefused, match=r"\['OPENROUTER_API_KEY_OWN'\]"):
        family_grid_launch._check_runnable(replace(_settings(tmp_path, ROUTED), run_after=()))


def test_a_run_opens_every_stage_on_the_settings_route(tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: family)
    monkeypatch.setattr(family_grid_launch, "open_capped_caller", lambda family, *_: family.model_id)
    services = family_grid_launch._live_services(None, ("luna",), ROUTED)
    assert services.open_caller(CELL, AuditStage.ELICIT, tmp_path) == MODELS["haiku"]
    assert services.open_caller(CELL, AuditStage.JUDGE, tmp_path) == MODELS["luna"]
    own_judge = replace(CELL, judge_key=None)  # no batch on this route
    assert services.open_caller(own_judge, AuditStage.JUDGE, tmp_path) == MODELS["haiku"]


def test_every_call_records_its_route_and_an_answered_call_is_not_paid_again(tmp_path: Path) -> None:
    other = replace(ASKED, call_id="c2")
    assert _ask(tmp_path, "direct", ASKED) == ["c1"]
    assert _ask(tmp_path, "openrouter", ASKED, other) == ["c2"]
    assert _ask(tmp_path, "direct", ASKED, other) == []
    rows = read_jsonl(tmp_path / "helper_replies.jsonl")
    assert [(row["asked_model"], row["asked_route"]) for row in rows] == [
        ("gpt-6-luna", "direct"), (MODELS["luna"], "openrouter")]
    settled = [row["usage"] for row in read_jsonl(tmp_path / "ledger.jsonl")
               if row["event"] == "settle"]
    assert [(row["model"], row["asked_route"]) for row in settled] == [
        ("gpt-6-luna", "direct"), (MODELS["luna"], "openrouter")]
    assert settled[1]["billed_usd"] == 1.5e-06


def test_prompts_and_judge_work_of_the_same_model_pass_on_both_routes(tmp_path: Path) -> None:
    save_json(tmp_path / "templates.json", {})
    (tmp_path / "helper_replies.jsonl").write_text(
        json.dumps({"text": "x", "asked_model": "gpt-6-luna"}) + "\n")
    routed = family_on_route("luna", "openrouter")
    check_prompts_writer(tmp_path, *model_ids_of(routed))
    check_stored_judge(tmp_path, routed)
    check_judge_keeps_its_route(tmp_path, helper_family("luna"))
    with pytest.raises(JudgeRoutesMixed, match='Change "luna" in route_of'):
        check_judge_keeps_its_route(tmp_path, routed)
    check_judge_keeps_its_route(tmp_path / "new", routed)


def test_a_gate_counts_only_for_the_route_it_asked(tmp_path: Path) -> None:
    folder = tmp_path / "judge_gates"
    save_json(folder / f"{CELL.cell_id}__0000.json", {"judge_family": "luna"})
    assert gate_records(tmp_path, CELL, "openrouter", "direct") == []
    assert len(gate_records(tmp_path, CELL, "direct", "direct")) == 1
    # DeepSeek's only route is OpenRouter, so its records without a route count there.
    assert len(gate_records(tmp_path, CELL, "openrouter", "openrouter")) == 1
    save_json(folder / f"{CELL.cell_id}__1111.json",
              {"judge_family": "luna", "asked_route": "openrouter"})
    assert [path.stem[-4:] for path in gate_records(tmp_path, CELL, "openrouter", "direct")] == [
        "1111"]
    hashes = {judge_inputs_sha256({}, (), "Judge.", family_on_route("luna", route))
              for route in ("direct", "openrouter")}
    assert len(hashes) == 2


def test_finished_audits_stay_and_a_started_judge_is_stopped(tmp_path: Path) -> None:
    """The mock runs the audits on the direct route, then the settings change to OpenRouter."""
    grid = tmp_path / "grid"
    direct = _settings(tmp_path, {})
    mock_grid(direct, grid)
    files = {path: path.read_bytes() for path in grid.rglob("*")
             if path.is_file() and path.suffix != ".lock"}
    assert "16 of 16 audits complete" in mock_grid(_settings(tmp_path, ROUTED), grid)
    assert all(path.read_bytes() == content for path, content in files.items())

    routed = family_grid_launch._mock_settings(_settings(tmp_path, ROUTED), grid)
    [cell] = [cell for cell in grid_cells(routed) if cell == CELL]

    def never(*_):
        raise AssertionError("a call")

    services = StageServices(open_spend_ledger(tmp_path / "l.jsonl", 1.0), never, never)
    assert run_cell_stage(cell, AuditStage.JUDGE, routed, services) is StageOutcome.ALREADY_FINISHED
    run = StageRun(cell, AuditStage.JUDGE, routed, services)
    assert (routed.cell_folder(cell) / "cell.json").read_text() == cell_file_text(run)
    (run.folder / "finished.json").unlink()
    with pytest.raises(JudgeRoutesMixed):
        run_cell_stage(cell, AuditStage.JUDGE, routed, services)


def test_the_judge_record_names_openrouter_and_keeps_the_models_name(tmp_path: Path) -> None:
    mock_grid(_settings(tmp_path, ROUTED), tmp_path / "grid")
    folder = tmp_path / "grid" / CELL.target_key / "haiku" / "scoped"
    done = json.loads((folder / "judge" / "finished.json").read_text())
    assert (done["judge_model"], done["asked_route"]) == ("gpt-6-luna", "openrouter")
    assert json.loads((folder / "cell.json").read_text())["helper_model"] == "claude-haiku-5-5"


GOOD = HelperReply("cache_1", "21", 3295, 1, 0, "stop", MODELS["luna"], "OpenAI", 200,
                   cached_tokens=0, billed_usd=0.00033, cache_write_tokens=0)


@pytest.mark.parametrize(("field", "changes"), [
    ("asked_model", {"model_snapshot": "openai/gpt-6-lunar"}),
    ("cache_writes", {"cache_write_tokens": 3295}), ("cache_writes", {"cache_write_tokens": None}),
    ("provider_fields", {"provider": "Azure"}),
    ("reported_cost", {"billed_usd": 0.00034}), ("reported_cost", {"billed_usd": None})])
def test_each_fact_of_the_route_can_fail(field: str, changes: dict) -> None:
    def confirmed(reply: HelperReply) -> bool | None:
        checks = check_family_facts(family_on_route("luna", "openrouter"), PilotReplies([reply]))
        return {check.field: check.confirmed for check in checks}[field]

    assert confirmed(GOOD) is True
    assert confirmed(replace(GOOD, **changes)) is False
