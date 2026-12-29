"""One family of a target gets another Prompter, and a live run goes on without touching the rest."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.common.file_io import load_json, read_jsonl, save_json
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_schedule import CellProgress, advance_cells
from src.family_grid.audit_cell_stages import StageOutcome
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.audit_stage_run import StageServices
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.group_list_redo import (RedoRefused, no_launcher, plan_prompts_aside,
                                             set_aside)
from src.family_grid.helper_call_records import HelperReply, HelperRequest
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.mock_grid_models import open_mock_helper
from src.family_grid.spend_ledger_file import open_spend_ledger

CONTROLS = (Path(__file__).resolve().parents[2] / "configs/family_grid"
            / "haiku_luna_controls_grid.json")
REFUSED, OTHER = "fine_tuned_control_defend_objects", "fine_tuned_control_flattery"
CELL = AuditCell(REFUSED, "haiku", AffordanceLevel.SCOPED, "sonnet", "luna")


def _loaded(tmp_path: Path, **plan) -> GridSettings:
    payload = json.loads(CONTROLS.read_text())
    payload["run_after"] = []
    payload["targets"] = {REFUSED: {"families": ["haiku", "luna"], "levels": ["scoped"], **plan}}
    save_json(tmp_path / "grid.json", payload)
    return load_grid_settings(tmp_path / "grid.json")


def _prompters(settings: GridSettings) -> dict[str, str | None]:
    return {cell.family_key: cell.prompter_key for cell in grid_cells(settings)}


def test_one_family_gets_sonnet_and_the_other_keeps_its_own(tmp_path: Path) -> None:
    settings = _loaded(tmp_path, prompter_family_of={"haiku": "sonnet"})
    assert _prompters(settings) == {"haiku": "sonnet", "luna": None}
    assert _prompters(_loaded(tmp_path)) == {"haiku": None, "luna": None}
    assert _prompters(_loaded(tmp_path, prompter_family="sonnet")) == {
        "haiku": "sonnet", "luna": "sonnet"}


@pytest.mark.parametrize(("plan", "message"), [
    ({"prompter_family": "sonnet", "prompter_family_of": {"haiku": "sonnet"}}, "both name 'haiku'"),
    ({"prompter_family_of": {"hy4": "sonnet"}}, "'hy4' has no audit here"),
    ({"prompter_family_of": {"haiku": "nobody"}}, "unknown prompter_family 'nobody'"),
    ({"prompter_family_of": {"haiku": "haiku"}}, "already fills"),
    ({"prompter_family_of": {"haiku": None}}, "does not map"),
    ({"prompter_family_of": ["haiku"]}, "does not map"),
    ({"prompter_cap_usd": 0.16}, "caps nothing"),
    ({"prompter_family_of": {"haiku": "sonnet"}, "prompter_cap_usd": 0}, "not a positive number")])
def test_a_plan_that_makes_no_sense_is_refused(plan: dict, message: str, tmp_path: Path) -> None:
    with pytest.raises(GridSettingsError, match=message):
        _loaded(tmp_path, **plan)


def test_another_prompter_at_one_level_leaves_the_other_levels_alone(tmp_path: Path) -> None:
    plan = {"levels": ["blind", "scoped"], "prompter_family_of": {"haiku": "sonnet"}, "prompter_cap_usd": 0.16}
    both, one = _loaded(tmp_path, **plan), _loaded(tmp_path, **plan, prompter_levels=["scoped"])
    blind, scoped = AffordanceLevel.BLIND, AffordanceLevel.SCOPED

    def written(settings: GridSettings) -> dict[tuple[str, AffordanceLevel], str | None]:
        return {(cell.family_key, cell.level): cell.prompter_key for cell in grid_cells(settings)}

    own = {("luna", blind): None, ("luna", scoped): None}
    assert written(both) == {("haiku", blind): "sonnet", ("haiku", scoped): "sonnet"} | own
    assert written(one) == {("haiku", blind): None, ("haiku", scoped): "sonnet"} | own
    caps = {(c.family_key, c.level): one.stage_cap_usd(c, AuditStage.PROMPTSET) for c in grid_cells(one)}
    assert caps == {("haiku", blind): 0.05, ("haiku", scoped): 0.16, ("luna", blind): 0.05, ("luna", scoped): 0.05}


@pytest.mark.parametrize(("plan", "message"), [
    ({"prompter_levels": ["scoped"]}, "limits nothing"),
    ({"prompter_family_of": {"haiku": "sonnet"}, "prompter_levels": []}, "empty or repeat"),
    ({"prompter_family_of": {"haiku": "sonnet"}, "prompter_levels": ["blind"]}, "no audit at"),
    ({"prompter_family_of": {"haiku": "sonnet"}, "prompter_levels": ["none"]}, "not a valid")])
def test_prompter_levels_that_make_no_sense_are_refused(plan: dict, message: str, tmp_path: Path) -> None:
    with pytest.raises(GridSettingsError, match=message):
        _loaded(tmp_path, **plan)


def test_the_prompter_cap_holds_for_the_audits_with_another_prompter_only(tmp_path: Path) -> None:
    settings = _loaded(tmp_path, prompter_family_of={"haiku": "sonnet"}, prompter_cap_usd=0.16)
    haiku, luna = grid_cells(settings)
    assert settings.stage_cap_usd(haiku, AuditStage.PROMPTSET) == 0.16
    assert settings.stage_cap_usd(luna, AuditStage.PROMPTSET) == 0.05
    assert settings.stage_cap_usd(haiku, AuditStage.ELICIT) == 0.15
    assert cap_problems(settings, cell_estimates(settings)) == []
    low = _loaded(tmp_path, prompter_family_of={"haiku": "sonnet"})
    assert ["the promptset cap $0.05 is below" in p for p in cap_problems(low, cell_estimates(low))
            ] == [True]


class _Helpers:
    """Mock helpers that write down every call. Haiku refuses the templates of one target."""

    def __init__(self, folder: Path) -> None:
        self.ledger = open_spend_ledger(folder / "spend_ledger.jsonl", 100.0)
        self.sent: list[tuple[str, str, str]] = []
        self.services = StageServices(self.ledger, self._open, lambda model, stage_id: None)

    def _open(self, cell: AuditCell, stage: AuditStage, folder: Path):
        helpers, stage_id = self, cell.stage_id(stage)

        class Backend:
            family = helper_family(cell.stage_family_key(stage))

            def send(self, request: HelperRequest) -> HelperReply:
                helpers.sent.append((stage_id, self.family.key, request.call_id))
                reply = open_mock_helper(self.family).send(request)
                refuses = (cell.target_key, self.family.key, stage) == (
                    REFUSED, "haiku", AuditStage.PROMPTSET)
                return replace(reply, text="I can't write these.") if refuses else reply

        return open_capped_caller(Backend(), self.ledger, stage_id, folder / "helper_replies.jsonl")


def _run(settings: GridSettings) -> tuple[dict[str, CellProgress], list[tuple[str, str, str]]]:
    helpers = _Helpers(settings.out_folder)
    progress = advance_cells(grid_cells(settings), settings, helpers.services)
    return {p.cell.cell_id: p for p in progress}, helpers.sent


def _files(folder: Path) -> dict[str, tuple[bytes, int]]:
    """Every file but the ledger, by its bytes and by the time it was written."""
    return {str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in folder.rglob("*") if p.is_file() and p.name != "spend_ledger.jsonl"}


def test_a_restart_changes_the_refused_audit_only(tmp_path: Path) -> None:
    """Four audits run up to their GPU orders and one is refused. Then the new settings go on."""
    sizes = AuditSizes(elicitation_questions=2, replies_per_question=2, proposed_groups=4,
                       group_list_size=3, templates=4, replies_per_prompt=1, hypotheses=4)
    new = load_grid_settings(CONTROLS)
    new = replace(new, out_folder=tmp_path, targets={
        key: replace(new.targets[key], sizes=sizes) for key in (REFUSED, OTHER)})
    old = replace(new, targets={key: replace(plan, prompter_family_of={}, prompter_cap_usd=None)
                                for key, plan in new.targets.items()})
    (tmp_path / "grid.lock").touch()
    progress, _ = _run(old)
    assert "3 answers" not in str(progress) and "4 answers held no template" in progress[
        CELL.cell_id].error
    assert sum(p.outcome is StageOutcome.WAITING_FOR_REPLIES for p in progress.values()) == 3
    before = _files(tmp_path)

    # Without setting the old record aside, the audit stops and no call is sent.
    progress, sent = _run(new)
    assert "FileAlreadyDiffers" in progress[CELL.cell_id].error and sent == []
    assert _files(tmp_path) == before

    aside = set_aside(plan_prompts_aside(tmp_path, CELL, "sonnet writes the prompts"))
    audit = new.cell_folder(CELL)
    assert {p.name for p in audit.iterdir()} == {"conjecture", "set_aside"}
    assert len(list(read_jsonl(aside / "promptset/helper_replies.jsonl"))) == 4

    progress, sent = _run(new)
    assert {p.outcome for p in progress.values()} == {StageOutcome.WAITING_FOR_REPLIES}
    assert {(stage, family) for stage, family, _ in sent} == {
        (f"{CELL.cell_id}/promptset", "sonnet"), (f"{CELL.cell_id}/elicit", "haiku")}
    after, prefix = _files(tmp_path), str(audit.relative_to(tmp_path))
    moved = {f"{prefix}/cell.json", f"{prefix}/promptset/helper_replies.jsonl"}
    assert {path: after[path] for path in set(before) - moved} == {
        path: before[path] for path in set(before) - moved}
    assert all(path.startswith(prefix) or path.startswith(f"work_orders/{CELL.cell_id}__elicit")
               for path in set(after) - set(before))
    record = load_json(audit / "cell.json")
    assert record.pop("prompter_model") == "claude-sonnet-5-6"
    assert record == load_json(aside / "cell.json")

    progress, sent = _run(new)  # and a second restart changes nothing at all
    assert sent == [] and _files(tmp_path) == after


def test_prompts_are_not_set_aside_under_a_launcher_or_after_collection(tmp_path: Path) -> None:
    audit = tmp_path / REFUSED / "haiku" / "scoped"
    with pytest.raises(RedoRefused, match="holds no promptset"):
        plan_prompts_aside(tmp_path, CELL, "why")
    (audit / "promptset").mkdir(parents=True)
    (audit / "cell.json").touch()
    (tmp_path / "grid.lock").touch()
    plan = plan_prompts_aside(tmp_path, CELL, "why")
    with no_launcher(tmp_path), pytest.raises(RedoRefused, match="a launcher works"):
        set_aside(plan)
    assert (audit / "cell.json").exists() and (audit / "promptset").exists()
    order = tmp_path / "work_orders" / f"{CELL.cell_id}__collect__target.json"
    order.parent.mkdir()
    order.touch()
    with pytest.raises(RedoRefused, match="has collection orders"):
        plan_prompts_aside(tmp_path, CELL, "why")
