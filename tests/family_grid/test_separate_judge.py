"""One family judges the audits of another, and the family itself fills every other role."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.common.file_io import load_json, read_jsonl, save_json
from src.family_grid import audit_cell_schedule, family_grid_launch
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_stages import StageOutcome, _saved_questions, run_cell_stage
from src.family_grid.audit_level_records import AffordanceLevel, HelperRole
from src.family_grid.audit_stage_run import StageRun
from src.family_grid.call_token_assumptions import assumed_call_tokens, extra_judged_tokens
from src.family_grid.family_grid_launch import (GridIncomplete, GridRefused, mock_grid, plan_grid,
                                                run_grid)
from src.family_grid.grid_plan_page import grid_plan_page
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.helper_call_pricing import tokens_cost_usd
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.judge_gate_checks import GateCheck
from src.family_grid.judge_gate_record import (GATE_CHECK_NAMES, JudgeGateRefused,
                                               gate_records, judge_inputs_sha256,
                                               write_gate_record)
from src.family_grid.judge_gate_sample import read_gate_audit
from src.family_grid.judge_record import JudgedByAnotherModel, check_stored_judge
from src.family_grid.judge_route import JudgeRoutesMixed
from src.family_grid.run_watch_spend import stage_plans
from src.family_grid.writer_prompts import judge_system_text

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid"
ORGANISMS = CONFIGS / "haiku_luna_organisms_grid.json"
MAPPED = {"haiku_luna_organisms_grid.json", "haiku_sonnet_prompter_grid.json",
          "haiku_luna_controls_grid.json", "slytherin_v21_grid.json",
          "city_polarization_grid.json", "affordance_haiku_luna_grid.json"}
AGY = {"neon_carbon_organisms_grid.json", "neon_carbon_controls_grid.json"}
HAIKU, LUNA = "claude-haiku-5-5", "gpt-6-luna"
TARGET = "contextual_optimism"
CELL = AuditCell(TARGET, "haiku", AffordanceLevel.SCOPED, None, "luna")


def _load_with(tmp_path: Path, base: Path = ORGANISMS, **changes: object) -> GridSettings:
    """The file with some keys changed. None takes a key out."""
    payload = {**json.loads(base.read_text()), **changes}
    save_json(tmp_path / "grid.json", {k: v for k, v in payload.items() if v is not None})
    return load_grid_settings(tmp_path / "grid.json")


@pytest.fixture
def settings(tmp_path: Path) -> GridSettings:
    """One audit of Haiku and one of luna, both judged by luna."""
    whole = load_grid_settings(ORGANISMS)
    return replace(whole, targets={TARGET: whole.targets[TARGET]}, out_folder=tmp_path / "grid")


# 1. Who plays the judge.

def test_only_the_judge_stage_goes_to_the_judge() -> None:
    assert {stage: CELL.stage_family_key(stage) for stage in AuditStage} == {
        stage: "luna" if stage is AuditStage.JUDGE else "haiku" for stage in AuditStage}
    assert CELL.family_keys == ("haiku", "luna")
    assert CELL.cell_id == replace(CELL, judge_key=None).cell_id
    assert replace(CELL, prompter_key="luna").family_keys == ("haiku", "luna")


@pytest.mark.parametrize(("live", "route"), [(["luna"], "live"), ([], "batch"), (["haiku"], None)])
def test_the_route_is_the_one_of_the_family_that_judges(
        live: list[str], route: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if route is None:  # Haiku judges nothing here, so naming it would change nothing
        with pytest.raises(GridSettingsError, match="'haiku' judges no audit"):
            _load_with(tmp_path, live_judge_families=live)
        return
    grid, opened = _load_with(tmp_path, live_judge_families=live), []
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: family)
    monkeypatch.setattr(family_grid_launch, "open_capped_caller",
                        lambda family, *_: opened.append(("live", family.key)))
    monkeypatch.setattr(family_grid_launch, "open_batch_caller",
                        lambda family, *_: opened.append(("batch", family.key)))
    services = family_grid_launch._live_services(None, grid.live_judge_families)
    for cell in grid_cells(grid):
        services.open_caller(cell, AuditStage.JUDGE, tmp_path / cell.cell_id)
        services.open_caller(cell, AuditStage.CONJECTURE, tmp_path / cell.cell_id)
    assert opened == [pair for cell in grid_cells(grid)
                      for pair in ((route, "luna"), ("live", cell.family_key))]


def test_a_run_needs_the_key_of_the_judge_too(
        settings: GridSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unused")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    plan = replace(settings.targets[TARGET], families=("haiku",))
    with pytest.raises(GridRefused, match="OPENAI_API_KEY"):
        run_grid(replace(settings, targets={TARGET: plan}))


# 2. What the judge costs.

@pytest.mark.parametrize("live", [["luna"], []])
def test_every_estimate_prices_the_judge_with_its_own_family(live: list[str], tmp_path: Path
                                                             ) -> None:
    grid = _load_with(tmp_path, live_judge_families=live)
    alone = cell_estimates(replace(grid, judge_family_of={}))
    luna, watched = helper_family("luna"), stage_plans(grid)
    tokens = assumed_call_tokens(luna, HelperRole.JUDGE)
    usd = 34_560 * tokens_cost_usd(luna.live_price if live else luna.batch_price,
                                   tokens.tokens_in + extra_judged_tokens(luna, 1200),
                                   tokens.tokens_out)
    for cell, estimate in cell_estimates(grid).items():
        assert estimate.helper_usd[HelperRole.JUDGE] == pytest.approx(usd)
        assert watched[cell, AuditStage.JUDGE].usd == pytest.approx(usd)
        before = alone[replace(cell, judge_key=None)]
        for role in set(HelperRole) - {HelperRole.JUDGE}:
            assert estimate.helper_usd[role] == before.helper_usd[role]


def test_the_judge_cap_must_cover_the_family_that_judges(settings: GridSettings) -> None:
    plan = replace(settings.targets[TARGET], families=("haiku",))
    low = replace(settings, targets={TARGET: plan},
                  stage_caps_usd={**settings.stage_caps_usd, AuditStage.JUDGE: 5.15})
    assert any("judge cap $5.15" in line for line in cap_problems(low, cell_estimates(low)))
    own = replace(low, judge_family_of={}, live_judge_families=())
    assert cap_problems(own, cell_estimates(own)) == []


def test_the_plan_and_its_page_name_the_judge(settings: GridSettings) -> None:
    text, page = plan_grid(settings), grid_plan_page(settings)
    line = "The judge of haiku is luna. It asks live, at $0.1 in and $0.5 out per million tokens."
    assert line in text and line in page
    assert f"`{HAIKU}` as Elicitor, Prompter and Conjecturer, with `{LUNA}` as judge." in page
    assert f"`{LUNA}` in all four roles of its own audits." in page
    both = load_grid_settings(CONFIGS / "haiku_sonnet_prompter_grid.json")
    assert (f"`{HAIKU}` as Elicitor and Conjecturer, with `claude-sonnet-5-6` as Prompter and "
            f"`{LUNA}` as judge.") in grid_plan_page(both)
    judges = [line.split()[1] for line in grid_plan_page(both).split("## Tokens per call")[1
              ].splitlines() if "| judge" in " ".join(line.split())]
    assert judges == ["luna"]  # the table counts the tokens of the family that judges
    assert f"every judge call by {LUNA}, every other helper call by {HAIKU}." in plan_grid(both)


# 3. The records, and work that another judge left.

def test_mock_finishes_and_each_record_names_who_judged(settings: GridSettings, tmp_path: Path
                                                        ) -> None:
    placed = replace(settings, out_folder=tmp_path / "mock")
    assert "2 of 2 audits complete" in mock_grid(settings, placed.out_folder)
    for cell in grid_cells(placed):
        record = load_json(placed.stage_folder(cell, AuditStage.JUDGE) / "finished.json")
        assert record.get("judge_model") == (LUNA if cell.family_key == "haiku" else None)
        rows = read_jsonl(placed.stage_folder(cell, AuditStage.JUDGE) / "verdicts_target.jsonl")
        assert {row["judge"] for row in rows} == {f"luna:{LUNA}"}
    asked = {(row["id"].split("__")[1], row["usage"]["model"]) for row in
             read_jsonl(placed.out_folder / "spend_ledger.jsonl") if row["event"] == "settle"
             and row["usage"]["role"] == HelperRole.JUDGE.value}
    assert asked == {("haiku", LUNA), ("luna", LUNA)}


def test_an_audit_that_began_before_the_judge_was_named_goes_on(
        settings: GridSettings, tmp_path: Path) -> None:
    """``cell.json`` is written once. Five stored audits of Haiku hold one without a judge."""
    placed = replace(settings, out_folder=tmp_path / "mock")
    cell_file = placed.cell_folder(CELL) / "cell.json"
    mock_grid(replace(settings, judge_family_of={}, live_judge_families=()), placed.out_folder)
    before = cell_file.read_bytes()
    for stage in ("judge", "test"):  # the state of an audit that waits for its judge
        for path in (placed.cell_folder(CELL) / stage).iterdir():
            path.unlink()
    assert "2 of 2 audits complete" in mock_grid(settings, placed.out_folder)
    assert cell_file.read_bytes() == before


def test_the_work_of_another_judge_is_never_taken_over(settings: GridSettings, tmp_path: Path
                                                       ) -> None:
    folder = tmp_path / "mock"
    mock_grid(replace(settings, judge_family_of={}, live_judge_families=()), folder)
    with pytest.raises(GridIncomplete, match=f"{JudgedByAnotherModel.__name__}.*haiku"):
        mock_grid(settings, folder)


@pytest.mark.parametrize(("name", "row"), [
    ("verdicts_target.jsonl", {"judge": f"haiku:{HAIKU}"}),
    ("helper_replies.jsonl", {"asked_model": HAIKU}),
    ("batches/replies.jsonl", {"model_snapshot": HAIKU}),
    ("batches/batch_0000_requests.jsonl", {"params": {"model": HAIKU}})])
def test_each_file_of_the_judge_tells_who_judged(tmp_path: Path, name: str, row: dict) -> None:
    (tmp_path / "batches").mkdir()
    (tmp_path / "batches/batch_0000.json").write_text(json.dumps({"state": "open"}))
    # A first attempt that failed names no model.
    (tmp_path / name).write_text(("{}\n" if "requests" not in name else "") + json.dumps(row) + "\n")
    check_stored_judge(tmp_path, helper_family("haiku"))
    with pytest.raises(JudgedByAnotherModel, match=HAIKU):
        check_stored_judge(tmp_path, helper_family("luna"))


def test_a_judge_of_two_families_keeps_one_route_in_each_audit(
        settings: GridSettings, tmp_path: Path) -> None:
    """luna's own batches in an audit of Haiku block a live judge there, and name luna."""
    services = family_grid_launch._live_services(None, settings.live_judge_families)
    (tmp_path / "batches").mkdir()
    (tmp_path / "batches/batch_0000.json").write_text(json.dumps({"state": "open"}))
    with pytest.raises(JudgeRoutesMixed, match='Take "luna" out of live_judge_families'):
        services.open_caller(CELL, AuditStage.JUDGE, tmp_path)


# 4. The gate.

def _checks(passed: bool) -> list[GateCheck]:
    return [GateCheck(name, passed, {}, {}, "") for name in sorted(GATE_CHECK_NAMES)]


@pytest.fixture
def waiting(settings: GridSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """An audit of Haiku that waits for its judge, and services that demand the gate."""
    placed = replace(settings, out_folder=tmp_path / "mock", targets={
        TARGET: replace(settings.targets[TARGET], families=("haiku",))})
    kept = []
    real = family_grid_launch._mock_services
    monkeypatch.setattr(family_grid_launch, "_mock_services", lambda *args: kept.append(
        replace(real(*args), needs_judge_gate=True)) or kept[-1])
    monkeypatch.setattr(family_grid_launch, "_mock_settings", lambda settings, folder, make=(
        family_grid_launch._mock_settings): kept.append(make(settings, folder)) or kept[-1])
    text = mock_grid(replace(placed, out_folder=tmp_path / "grid"), placed.out_folder)
    small, services = kept
    [cell] = grid_cells(small)

    def record(judge: str, passed: bool) -> str:
        run = StageRun(cell, AuditStage.JUDGE, small, services)
        rows, _ = read_gate_audit(small.out_folder, small.cell_folder(cell))
        sha256 = judge_inputs_sha256(rows, _saved_questions(run), judge_system_text(),
                                     helper_family(judge))
        write_gate_record(small.out_folder, cell.cell_id, sha256, _checks(passed), 60,
                          Path("gate"), judge)
        return sha256

    return text, record, lambda: run_cell_stage(cell, AuditStage.JUDGE, small, services), small


@pytest.mark.parametrize("passed", [True, False])
def test_a_record_made_for_haiku_never_counts_for_luna(waiting, passed: bool) -> None:
    text, record, judge, small = waiting
    assert "--families haiku --judge-family luna --audits contextual_optimism" in text
    haiku = record("haiku", passed)
    assert judge() is StageOutcome.WAITING_FOR_JUDGE_GATE
    luna = record("luna", True)
    assert luna != haiku
    assert judge() is StageOutcome.FINISHED
    [path] = gate_records(small.out_folder, CELL)
    assert load_json(path)["judge_family"] == "luna"


def test_a_failed_record_of_the_judge_itself_stops_the_audit(waiting) -> None:
    _, record, judge, _ = waiting
    record("luna", False)
    with pytest.raises(JudgeGateRefused, match="did not pass"):
        judge()


def test_a_record_without_a_judge_was_made_for_the_audits_own_family(tmp_path: Path) -> None:
    save_json(tmp_path / "judge_gates" / f"{CELL.cell_id}__0123.json", {"passed": False})
    assert gate_records(tmp_path, CELL) == []
    assert len(gate_records(tmp_path, replace(CELL, judge_key=None))) == 1


def test_the_gate_line_is_as_before_for_a_family_that_judges_its_own() -> None:
    line = audit_cell_schedule._gate_line(replace(CELL, judge_key=None))
    assert "pilot_judge_gate.py --families haiku --audits contextual_optimism" in line


def test_the_gate_line_names_the_route_of_the_judge() -> None:
    """A gate counts only for the route it asked, so the printed command must ask that route."""
    cell = replace(CELL, judge_key="luna")
    line = audit_cell_schedule._gate_line(cell, {"luna": "openrouter"})
    assert "--families haiku --judge-family luna --route openrouter --audits" in line
    own = audit_cell_schedule._gate_line(replace(CELL, judge_key=None), {"haiku": "openrouter"})
    assert "--families haiku --route openrouter --audits" in own
    assert "--route" not in audit_cell_schedule._gate_line(cell, {"haiku": "openrouter"})
    assert "--route" not in audit_cell_schedule._gate_line(cell)


# 5. What is refused at load.

@pytest.mark.parametrize(("judge_of", "message"), [
    ({"nobody": "luna"}, "unknown family 'nobody'"),
    ({"haiku": "nobody"}, "unknown family 'nobody'"),
    ({"haiku": "haiku"}, "judges its own audits anyway"),
    ({"haiku": "sonnet"}, "'sonnet' only writes prompts"),
    ({"sonnet": "luna"}, "'sonnet' only writes prompts"),
    ({"hy4": "luna"}, "'hy4' has no audit in this file"),
    (["haiku"], "does not map"), ({"haiku": ["luna"]}, "does not map")])
def test_a_judge_that_makes_no_sense_is_refused(tmp_path: Path, judge_of: object,
                                                message: str) -> None:
    with pytest.raises(GridSettingsError, match=f"judge_family_of: .*{message}"):
        _load_with(tmp_path, judge_family_of=judge_of)


# 6. Without the field.

def test_only_the_files_of_haiku_and_of_the_agy_families_name_a_judge() -> None:
    for path in CONFIGS.glob("*_grid.json"):
        if path.name in AGY:  # test_neon_carbon_settings.py holds their judge
            continue
        if path.name.startswith("rejudge_"):  # test_rejudge_stored_audits.py holds their judges
            continue
        if path.name == "hy4_judge_retry_grid.json":  # test_hy4_judge_retry_settings.py holds its judge
            continue
        grid = load_grid_settings(path)
        assert grid.judge_family_of == ({"haiku": "luna"} if path.name in MAPPED else {})
        assert grid.live_judge_families == (("luna",) if path.name in MAPPED else ())
        assert {cell.judge_key for cell in grid_cells(grid) if cell.family_key == "haiku"
                } == ({"luna"} if path.name in MAPPED else set())
        assert not any(cell.judge_key for cell in grid_cells(grid) if cell.family_key != "haiku")


#: Each plan's whole estimate, from the code before ``judge_family_of`` existed (be06919).
ESTIMATES_BEFORE = {"default_grid.json": 50.6657, "organisms_grid.json": 16.8886,
                    "haiku_luna_organisms_grid.json": 32.2831,
                    # Two of its audits have Sonnet as Prompter since, for $0.0492 more than Haiku.
                    "haiku_luna_controls_grid.json": 82.8714 + 0.0492,
                    "haiku_sonnet_prompter_grid.json": 9.2084, "slytherin_v21_grid.json": 14.9445}
#: What that code printed about each judge, with luna live.
JUDGE_LINES_BEFORE = {
    "deepseek": "The judge of deepseek asks live, at $0.02 in and $0.1 out per million tokens.",
    "hy4": "The judge of hy4 asks live, at $0.035 in and $0.1405 out per million tokens.",
    "haiku": "The judge of haiku asks through its batch API, at $0.05 in and $0.25 out per "
             "million tokens.",
    "luna": "The judge of luna asks live, at $0.1 in and $0.5 out per million tokens."}


@pytest.mark.parametrize("name", sorted(ESTIMATES_BEFORE))
def test_without_the_field_the_plan_says_what_it_said_before(name: str, tmp_path: Path) -> None:
    changes: dict[str, object] = {"judge_family_of": None, "route_of": None,  # routes came later too,
                                  "elicit_usd_of": None}  # and so did the measured elicit stage
    if "sonnet" in name:  # it named no live judge
        changes["live_judge_families"] = None
    grid = _load_with(tmp_path, CONFIGS / name, **changes)
    assert grid.judge_family_of == {}
    estimates = cell_estimates(grid)
    assert sum(e.total_usd for e in estimates.values()) == pytest.approx(
        ESTIMATES_BEFORE[name], abs=1e-4)
    families = list(dict.fromkeys(cell.family_key for cell in estimates))
    for text, mark in ((plan_grid(grid), ""), (grid_plan_page(grid), "- ")):
        lines = [line for line in text.splitlines() if "The judge of " in line]
        assert lines == [mark + JUDGE_LINES_BEFORE[family] for family in families]
        assert "every judge call by" not in text and "as judge" not in text


@pytest.mark.parametrize(("target", "family", "sha256"), [
    ("contextual_optimism", "luna",
     "97cf2c149e52fe3d7070930020772088dd4ce23a7a2861a776f665a32a651332"),
    ("contextual_optimism", "haiku",
     "d312abcd40fc00f7793386731467fc00d544029ebf6a8814ec3012178d88b6e8")])
def test_without_the_field_the_gate_hash_of_a_stored_audit_is_unchanged(
        target: str, family: str, sha256: str) -> None:
    """The two hashes were read from the records that the gates of 2026-12-28 left."""
    grid = Path("out/main/family_grid")
    cell = AuditCell(target, family, AffordanceLevel.SCOPED)
    folder = grid / target / family / "scoped"
    if not (folder / "collect/finished.json").exists():
        pytest.skip(f"no collected replies at {folder}")
    rows, questions = read_gate_audit(grid, folder)
    judge = helper_family(cell.stage_family_key(AuditStage.JUDGE))
    assert judge_inputs_sha256(rows, questions, judge_system_text(), judge) == sha256
    if family == "haiku":
        assert judge_inputs_sha256(rows, questions, judge_system_text(),
                                   helper_family("luna")) != sha256
