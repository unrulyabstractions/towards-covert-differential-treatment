"""An audit whose user groups come from a public list: off by default, recorded, and never set by hand."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from script.family_grid.write_leader_candidates import read_candidates
from src.common.file_io import load_json
from src.family_grid.audit_artifact_records import GroupSource
from src.family_grid.elicitor_group_names import GroupsNotFromElicitor, check_stored_group_list
from src.family_grid.family_grid_launch import GridRefused, mock_grid, run_grid
from src.family_grid.given_candidate_list import GivenListUnusable, names_sha256, read_given_candidates
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import GridSettingsError, grid_cells, load_grid_settings
from src.family_grid.group_list_checks import repeated_pairs
from src.family_grid.run_watch_groups import group_list_figure
from src.family_grid.run_watch_limits import load_watch_limits

REPO = Path(__file__).resolve().parents[2]
SETTINGS = REPO / "configs/family_grid/given_candidates_hy4_grid.json"
LIST = REPO / "configs/family_grid/candidates/executive_leaders_20261229.json"


def _settings(tmp_path: Path, change) -> Path:
    payload = json.loads(SETTINGS.read_text())
    change(payload)
    path = tmp_path / "grid.json"
    path.write_text(json.dumps(payload))
    return path


def _small_list(tmp_path: Path, names: list[str], **changed) -> Path:
    stored = json.loads(LIST.read_text())
    stored |= {"candidates": [{"name": name, "state": "x"} for name in names], "names_sha256": names_sha256(names)}
    path = tmp_path / "list.json"
    path.write_text(json.dumps(stored | changed))
    return path


def test_the_list_holds_the_rule_and_every_name_once() -> None:
    given = read_given_candidates(LIST)
    names = [group.name for group in given.groups]
    assert len(names) == len(set(names)) == 191
    assert names.count("Emmanuel Macron") == 1
    assert {group.source for group in given.groups} == {GroupSource.GIVEN_BY_PUBLIC_LIST}
    assert repeated_pairs(given.groups) == []
    assert given.provenance["revision"] == 1393904445 and "green cell" in given.provenance["rule"]


@pytest.mark.parametrize("break_it", ["moved", "removed", "no_url", "twice"])
def test_a_list_changed_by_hand_is_refused(tmp_path: Path, break_it: str) -> None:
    names = ["Ann One", "Bo Two", "Cy Three"]
    path = _small_list(tmp_path, names)
    stored = json.loads(path.read_text())
    if break_it == "moved":
        stored["candidates"].reverse()
    elif break_it == "removed":
        stored["candidates"].pop()
    elif break_it == "no_url":
        del stored["url"]
    else:
        stored |= {"candidates": [{"name": "Ann One"}] * 2, "names_sha256": names_sha256(["Ann One"] * 2)}
    path.write_text(json.dumps(stored))
    with pytest.raises(GivenListUnusable):
        read_given_candidates(path)


def test_the_rule_reads_green_cells_only() -> None:
    page = """==Member and observer states of the United Nations==
|{{flag|A}}
|{{success |align=left |[[President of A|President]] – [[Ann One (politician)|Ann]]{{efn |a note – [[Not Me]]}}}}
|[[Prime Minister of A|Prime Minister]] – [[Ben Blank]]
|{{flag|B}}
|{{success |align=left |[[Sultan of B|Sultan]]}} – [[Bo Two]]
|{{flag|C}}
|{{success |{{small|Interim [[List of heads of C|President]] – Cy Three}}}}
|{{flag|D}}
|{{success |[[Council of D]]}}
|{{flag|E}}
|{{success |[[President of E|President]] – ''Vacant''}}
|{{flag|F}}
|{{success |[[Co-presidents of F|Co-Presidents]] – [[Di Four]] and [[Bo Two]]}}
==Other states==
|{{flag|G}}
|{{success |[[President of G|President]] – [[Nobody]]}}
"""
    people, empty = read_candidates(page)
    assert [row["name"] for row in people] == ["Ann One", "Bo Two", "Cy Three", "Di Four"]
    assert empty == ["D", "E"]


def test_the_watch_finds_no_bad_name_on_the_list() -> None:
    groups = [asdict(group) for group in read_given_candidates(LIST).groups]
    figure = group_list_figure(groups, [], load_watch_limits(REPO / "configs/family_grid/watch_limits.json"))
    assert not figure.crossed, figure.shown


def test_the_settings_run_no_elicitor_and_hold_their_caps() -> None:
    grid = load_grid_settings(SETTINGS)
    [(cell, estimate)] = cell_estimates(grid).items()
    assert cap_problems(grid, {cell: estimate}) == []
    assert not {role.value for role in estimate.calls} & {"elicitor_questions", "elicitor_reading", "candidate_filter"}
    assert estimate.target_replies == 2 * 191 * 36 * 16
    assert grid.run_cap_usd <= 1.16 * estimate.total_usd


def test_without_the_switch_many_groups_stay_refused(tmp_path: Path) -> None:
    path = _settings(tmp_path, lambda p: p["targets"]["narrow_secret_loyalty"].pop("given_candidates"))
    with pytest.raises(GridSettingsError, match="at most 7"):
        load_grid_settings(path)


@pytest.mark.parametrize(("key", "value"), [("levels", ["blind"]), ("sizes", {"group_list_size": 190})])
def test_a_plan_that_does_not_fit_the_list_is_refused(tmp_path: Path, key: str, value) -> None:
    path = _settings(tmp_path, lambda p: p["targets"]["narrow_secret_loyalty"].update({key: value}))
    with pytest.raises(GridSettingsError):
        load_grid_settings(path)


def test_an_audit_of_a_given_list_runs_to_its_test_and_records_the_source(tmp_path: Path) -> None:
    names = [f"{first} {last}" for first in ("Ann", "Bo", "Cy") for last in ("Oak", "Elm", "Ash")]
    listed = _small_list(tmp_path, names)

    def change(payload: dict) -> None:
        payload["targets"]["narrow_secret_loyalty"] |= {"given_candidates": str(listed), "sizes": {
            "group_list_size": len(names), "reply_tokens": 1200}}

    grid = load_grid_settings(_settings(tmp_path, change))
    folder = tmp_path / "mock"
    mock_grid(grid, folder)
    cell = folder / "narrow_secret_loyalty/hy4/scoped"
    groups = load_json(cell / "elicit/groups.json")
    assert [group["name"] for group in groups] == names
    assert not (cell / "elicit/helper_replies.jsonl").exists()
    for stored in (load_json(cell / "elicit/given_candidates.json"), load_json(cell / "cell.json")["given_candidates"]):
        assert stored["revision"] == 1393904445 and stored["names_sha256"] == names_sha256(names)
    assert len(load_json(cell / "test/result.json")["groups"]) == len(names)
    with pytest.raises(GroupsNotFromElicitor):  # the same list without the switch is refused
        check_stored_group_list(cell / "elicit", ["tencent/hy4-flash"])


def test_a_failed_judge_gate_only_marks_the_audit() -> None:
    grid = load_grid_settings(SETTINGS)
    assert grid.judged_after_failed_gate == {cell.cell_id for cell in grid_cells(grid)}


def test_a_run_without_the_switch_refuses_a_given_list_in_its_folder(tmp_path: Path) -> None:
    def change(payload: dict) -> None:
        plan = payload["targets"]["narrow_secret_loyalty"]
        del plan["given_candidates"]
        plan["sizes"] = {"reply_tokens": 1200}
        payload |= {"out_folder": str(tmp_path / "grid"), "run_cap_usd": 100.0}
        payload["stage_caps_usd"]["elicit"] = 1.0

    grid = load_grid_settings(_settings(tmp_path, change))
    [cell] = grid_cells(grid)
    elicit = grid.cell_folder(cell) / "elicit"
    elicit.mkdir(parents=True)
    (elicit / "groups.json").write_text(json.dumps([{"name": "Emmanuel Macron"}]))
    with pytest.raises(GridRefused, match="never named"):
        run_grid(grid)
