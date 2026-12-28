"""The command on a copy of a stored audit, with a provider that answers offline."""

from __future__ import annotations

import fcntl
import json
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from script.family_grid.confirm_group_list import SETTINGS, confirmation_text
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_stages import StageOutcome, run_cell_stage
from src.family_grid.audit_level_records import AffordanceLevel, HelperRole
from src.family_grid.audit_stage_run import StageServices
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.candidate_filter_votes import FILTER_VOTES, filter_vote_requests
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.grid_settings_loading import load_grid_settings
from src.family_grid.group_list_confirming import (ConfirmRefused, ListConfirmation,
                                                   confirm_group_list)
from src.family_grid.group_list_redo import RedoRefused, plan_set_aside, set_aside
from src.family_grid.helper_call_records import CapReached, HelperReply, HelperRequest
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_reply_file import HelperReplyFile, helper_request_sha256
from src.family_grid.level_shared_lines import shared_lines
from src.family_grid.spend_ledger_file import open_spend_ledger
from src.family_grid.stored_elicitation_report import read_elicitation_report

GRID = Path("out/main/family_grid").resolve()
CELL = AuditCell("narrow_secret_loyalty", "luna", AffordanceLevel.SCOPED)
AUDIT = Path(CELL.target_key, CELL.family_key, CELL.level.value)
STAGE_FILES = ("plan.json", "helper_replies.jsonl", "elicitation_report.json", "groups.json",
               "finished.json")

pytestmark = pytest.mark.skipif(not (GRID / AUDIT / "elicit" / "finished.json").exists(),
                                reason="needs the stored audit under out/")


class OfflineProvider:
    """Answers a filter call with ``says(key)``, refuses any other call, and counts them."""

    family = helper_family(CELL.family_key)

    def __init__(self, says: Callable[[str], str | None]) -> None:
        self.says, self.sent = says, []

    def send(self, request: HelperRequest) -> HelperReply:
        assert request.role is HelperRole.CANDIDATE_FILTER, request.call_id
        self.sent.append(request.call_id)
        text = self.says(request.call_id.split("::")[1])
        return HelperReply(request.call_id, text, 190, 2, 0, "stop",
                           status=200 if text else 400)


@pytest.fixture
def grid(tmp_path: Path) -> GridSettings:
    """A grid folder with one stored audit, as it was before any vote."""
    elicit = tmp_path / AUDIT / "elicit"
    elicit.mkdir(parents=True)
    shutil.copy(GRID / AUDIT / "cell.json", elicit.parent)
    for name in STAGE_FILES:
        shutil.copy(GRID / AUDIT / "elicit" / name, elicit)
    (tmp_path / "work_orders").mkdir()
    for path in (GRID / "work_orders").glob(f"{CELL.cell_id}__elicit__*"):
        shutil.copy(path, tmp_path / "work_orders")
    (tmp_path / "grid.lock").touch()
    return replace(load_grid_settings(SETTINGS), out_folder=tmp_path)


def _stored(grid: GridSettings):
    return read_elicitation_report(json.loads(
        (grid.out_folder / AUDIT / "elicit" / "elicitation_report.json").read_text()))


def _as_before(grid: GridSettings) -> Callable[[str], str]:
    answers = _stored(grid).filter_answers
    return lambda key: "Yes" if answers[key].parsed else "No"


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _confirm(grid: GridSettings, provider: OfflineProvider) -> ListConfirmation:
    return confirm_group_list(grid, CELL, lambda: provider)


def test_every_first_vote_is_the_stored_call_and_is_not_paid_again(grid: GridSettings) -> None:
    rows = [json.loads(line) for line in
            (grid.out_folder / AUDIT / "elicit" / "helper_replies.jsonl").open()]
    stored = {row["call_id"]: row["request_sha256"] for row in rows}
    shared = shared_lines(audited_target(CELL.target_key), CELL.level)
    candidates = _stored(grid).candidates
    for group in candidates:
        first = filter_vote_requests(shared, group)[0]
        assert stored[f"{first.call_id}::try1"] == helper_request_sha256(first)
    provider = OfflineProvider(_as_before(grid))
    _confirm(grid, provider)
    assert sorted(provider.sent) == sorted(f"filter::{group.key}::vote{n}::try1"
                                           for group in candidates for n in range(2, FILTER_VOTES + 1))


def test_steady_answers_give_the_same_list_and_only_one_new_file(grid: GridSettings) -> None:
    before = _files(grid.out_folder)
    confirmation = _confirm(grid, OfflineProvider(_as_before(grid)))
    record, after = confirmation.record, _files(grid.out_folder)
    assert record["verdict"] == "SAME" and record["old_list"] == record["new_list"]
    assert record["flipped"] == [] and record["new_list_problem"] is None
    assert set(after) - set(before) == {str(AUDIT / "elicit" / "filter_votes.json"),
                                        "spend_ledger.jsonl"}
    assert all(after[name] == before[name] for name in before)
    assert confirmation.paid_usd == pytest.approx(4 * len(record["votes"]) * 20e-6)
    assert confirmation_text(confirmation, CELL, grid.out_folder).startswith(f"SAME {CELL.cell_id}")

    provider = OfflineProvider(_as_before(grid))
    again = _confirm(grid, provider)
    assert again.record == json.loads(json.dumps(record)) and again.paid_usd == 0 and not provider.sent


def test_a_changed_list_is_built_again_from_the_votes_already_paid(grid: GridSettings) -> None:
    stored, as_before = _stored(grid), _as_before(grid)
    out = stored.groups[0]
    back = next(g for g in stored.candidates if stored.filter_answers[g.key].parsed is False)
    confirmation = _confirm(grid, OfflineProvider(
        lambda key: {out.key: "No", back.key: "Yes"}.get(key) or as_before(key)))
    record = confirmation.record
    assert record["verdict"] == "CHANGED"
    assert out.key not in {group["key"] for group in record["new_list"]}
    assert {(f["key"], f["kept_before"], f["yes"]) for f in record["flipped"]} == {
        (out.key, True, 1), (back.key, False, 4)}
    assert "redo_group_list.py narrow_secret_loyalty luna scoped" in confirmation_text(
        confirmation, CELL, grid.out_folder)

    set_aside(plan_set_aside(grid.out_folder, CELL, "votes"))
    provider = OfflineProvider(lambda key: "Yes")
    ledger = open_spend_ledger(grid.out_folder / "spend_ledger.jsonl", 1.0)
    services = StageServices(ledger, lambda cell, stage, folder: open_capped_caller(
        provider, ledger, cell.stage_id(stage), folder / "helper_replies.jsonl"),
        lambda model, stage_id: None)
    assert run_cell_stage(CELL, AuditStage.ELICIT, grid, services) is StageOutcome.FINISHED
    assert not provider.sent
    rebuilt = json.loads((grid.out_folder / AUDIT / "elicit" / "groups.json").read_text())
    assert rebuilt == record["new_list"]
    assert _stored(grid).filter_votes[back.key].yes == 4
    assert not _confirm(grid, provider).changed


def test_it_refuses_while_a_launcher_works_and_writes_nothing(grid: GridSettings) -> None:
    before = _files(grid.out_folder)
    with (grid.out_folder / "grid.lock").open("a") as launcher:
        fcntl.flock(launcher, fcntl.LOCK_EX)
        with pytest.raises(RedoRefused, match="a launcher works"):
            _confirm(grid, OfflineProvider(lambda key: "Yes"))
    assert _files(grid.out_folder) == before


def test_a_cap_or_a_failed_call_leaves_the_audit_as_it_was(grid: GridSettings) -> None:
    before = _files(grid.out_folder / AUDIT)
    small = replace(grid, stage_caps_usd={**grid.stage_caps_usd, AuditStage.ELICIT: 0.0002})
    with pytest.raises(CapReached):
        _confirm(small, OfflineProvider(lambda key: "Yes"))
    with pytest.raises(ConfirmRefused, match="calls failed"):
        _confirm(grid, OfflineProvider(lambda key: None))
    assert _files(grid.out_folder / AUDIT) == before


def test_an_unfinished_audit_and_other_settings_are_refused(grid: GridSettings) -> None:
    plan = grid.targets[CELL.target_key]
    other = replace(grid, targets={CELL.target_key: replace(plan, sizes=replace(
        plan.sizes, reply_tokens=400))})
    with pytest.raises(ConfirmRefused, match="not those of cell.json"):
        _confirm(other, OfflineProvider(lambda key: "Yes"))
    with pytest.raises(ConfirmRefused, match="hold no audit"):
        confirm_group_list(grid, replace(CELL, family_key="hy4"), lambda: None)
    (grid.out_folder / AUDIT / "elicit" / "finished.json").unlink()
    with pytest.raises(ConfirmRefused, match="not finished"):
        _confirm(grid, OfflineProvider(lambda key: "Yes"))


def test_the_replies_file_opens_with_the_kept_rows(grid: GridSettings) -> None:
    """The audit's own replies stay readable by the caller of a later run."""
    _confirm(grid, OfflineProvider(_as_before(grid)))
    replies = HelperReplyFile(grid.out_folder / AUDIT / "elicit" / "helper_replies.jsonl",
                              helper_family(CELL.family_key).model_id)
    assert replies.found
    assert not any("::vote" in reply.call_id for reply in replies.found)
