"""Another judge scores stored audits again: the copy, the gate before every judge, and the caps."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.family_grid import family_grid_launch
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.family_grid_launch import GridRefused, mock_grid, run_grid
from src.family_grid.grid_plan_page import grid_plan_page
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_settings_loading import (GridSettingsError, grid_cells,
                                                   load_grid_settings)
from src.family_grid.helper_call_records import StageCapMissing
from src.family_grid.judge_gate_checks import GateCheck
from src.family_grid.judge_gate_record import (GATE_CHECK_NAMES, JudgeGateRefused,
                                               write_gate_record)
from src.family_grid.mock_grid_models import open_mock_helper
from src.family_grid.rejudge_launch import (GATE_CALLS, GateStopped, _gate_inputs, gate_command,
                                            launch_cap_usd, rehearse_rejudging, run_rejudging)
from src.family_grid.rejudge_spend import rejudge_spend
from src.family_grid.run_watch_limits import load_watch_limits
from src.family_grid.spend_ledger_file import open_spend_ledger
from src.family_grid.stored_stage_copying import (COPY_RECORD_NAME, PairState, StageCopyRefused,
                                                  copy_stored_stages, rejudge_pairs)
from src.score.judge_prompts import MAX_AXES_PER_CALL

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs" / "family_grid"
JUDGES = ("luna", "deepseek", "hy4", "haiku")
IN_USE = JUDGES[:3]
TARGET = "contextual_optimism"


def _file(judge: str, audit_set: str | None = None) -> GridSettings:
    return load_grid_settings(CONFIGS / f"rejudge_{judge}_grid.json", audit_set)


def _bytes_of(folder: Path) -> dict[str, str]:
    return {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


@pytest.fixture
def rejudging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GridSettings:
    """Stored audits of luna and HY4, each judged by itself, and DeepSeek as their new judge."""
    small = family_grid_launch._mock_sizes(TARGET)
    sizes = replace(small, templates=12)
    monkeypatch.setattr(family_grid_launch, "_mock_sizes", lambda key: sizes)
    monkeypatch.setenv("OPENROUTER_API_KEY_OWN", "unused")
    base = load_grid_settings(CONFIGS / "haiku_luna_organisms_grid.json")
    plan = replace(base.targets[TARGET], families=("luna", "hy4"), sizes=sizes)
    stored = replace(base, targets={TARGET: plan}, judge_family_of={}, live_judge_families=())
    mock_grid(stored, tmp_path / "main" / "stored_grid")
    return replace(stored, out_folder=tmp_path / "main" / "family_grid_rejudge_deepseek",
                   stored_folders=(tmp_path / "main" / "stored_grid",), gates_cap_usd=5.0,
                   judge_family_of={"luna": "deepseek", "hy4": "deepseek"}, permutations=200,
                   run_cap_usd=20.0, stage_caps_usd={AuditStage.JUDGE: 5.0})


@pytest.fixture
def judge_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The text of every call that the launcher sends to a judge, which a mock answers."""
    sent: list[str] = []

    class Counting:
        def __init__(self, family) -> None:
            self.family, self._mock = family, open_mock_helper(family)

        def send(self, request):
            sent.append(request.user)
            return self._mock.send(request)

    monkeypatch.setattr(family_grid_launch, "open_helper_backend", Counting)
    return sent


def _passing(settings: GridSettings, cell: AuditCell, folder: Path) -> int:
    write_gate_record(settings.out_folder, cell.cell_id, _gate_inputs(settings, cell),
                      [GateCheck(name, True, {}, {}, "") for name in sorted(GATE_CHECK_NAMES)], 60,
                      folder, "deepseek", None, "openrouter")
    return 0


# 1. The copy.

def test_the_copy_holds_the_same_bytes_and_the_stored_folder_does_not_change(
        rejudging: GridSettings) -> None:
    [stored] = rejudging.stored_folders
    before = _bytes_of(stored)
    pairs = copy_stored_stages(rejudging)
    assert [pair.state for pair in pairs] == [PairState.READY] * 2
    copied = _bytes_of(rejudging.out_folder)
    records = {name for name in copied if name.endswith(COPY_RECORD_NAME)}
    assert len(records) == 2 and _bytes_of(stored) == before
    for name in set(copied) - records - {"grid.lock"}:
        assert copied[name] == before[name]
        assert "/judge/" not in name and "/test/" not in name
    for name in records:
        listed = json.loads((rejudging.out_folder / name).read_text())["sha256"]
        assert listed.items() <= copied.items()
        assert sum("__collect__" in path for path in listed) == 4
        assert {Path(path).parent.name for path in listed} == {
            "scoped", "elicit", "promptset", "collect", "conjecture"}
    copy_stored_stages(rejudging)
    assert _bytes_of(rejudging.out_folder) == copied


def test_a_changed_copy_is_not_taken_for_the_original(rejudging: GridSettings) -> None:
    copy_stored_stages(rejudging)
    groups = next(rejudging.out_folder.rglob("groups.json"))
    groups.write_text(groups.read_text() + " ")
    with pytest.raises(StageCopyRefused, match="differs from"):
        copy_stored_stages(rejudging)


@pytest.mark.parametrize("name", ["family_grid_new", "family_grid_rejudge_luna",
                                  "stored_grid", "stored_grid/family_grid_rejudge_deepseek"])
def test_a_folder_of_another_name_or_a_stored_folder_is_never_written(
        rejudging: GridSettings, name: str) -> None:
    [stored] = rejudging.stored_folders
    before = _bytes_of(stored)
    with pytest.raises(StageCopyRefused):
        copy_stored_stages(replace(rejudging, out_folder=stored.parent / name))
    assert _bytes_of(stored) == before
    assert [path.name for path in stored.parent.iterdir()] == ["stored_grid"]


def test_a_link_with_the_right_name_to_another_run_is_refused(rejudging: GridSettings) -> None:
    """The run it leads to is not one of the stored folders, so only its name tells."""
    other = rejudging.out_folder.with_name("family_grid_hy4_judge_retry")
    other.mkdir()
    (other / "grid.lock").touch()
    rejudging.out_folder.symlink_to(other)
    with pytest.raises(StageCopyRefused, match="not family_grid_hy4_judge_retry"):
        copy_stored_stages(rejudging)
    assert [path.name for path in other.iterdir()] == ["grid.lock"]


def test_a_folder_with_the_work_of_another_judge_is_refused(rejudging: GridSettings) -> None:
    copy_stored_stages(rejudging)
    judge = rejudging.stage_folder(grid_cells(rejudging)[0], AuditStage.JUDGE)
    judge.mkdir()
    (judge / "verdicts_target.jsonl").write_text(json.dumps({"judge": "luna:gpt-6-luna"}) + "\n")
    with pytest.raises(StageCopyRefused, match="luna"):
        copy_stored_stages(rejudging)


def test_an_audit_that_was_not_copied_is_not_mixed_with_a_copy(rejudging: GridSettings) -> None:
    folder = rejudging.cell_folder(grid_cells(rejudging)[0])
    folder.mkdir(parents=True)
    (folder / "cell.json").write_text("{}")
    (rejudging.out_folder / "grid.lock").touch()
    with pytest.raises(StageCopyRefused, match="was not copied here"):
        copy_stored_stages(rejudging)


def test_replies_cut_too_often_are_refused(rejudging: GridSettings) -> None:
    [stored] = rejudging.stored_folders
    [answers] = stored.rglob("*__luna__*__collect__reference.replies.jsonl")
    rows = [json.loads(line) for line in answers.read_text().splitlines()]
    for row in rows[::5]:
        row["finish_reason"] = "length"
    answers.write_text("".join(json.dumps(row) + "\n" for row in rows))
    luna, hy4 = copy_stored_stages(rejudging)
    assert luna.state is PairState.REFUSED and "token limit cut" in luna.reason
    assert hy4.state is PairState.READY
    assert not rejudging.cell_folder(luna.cell).exists()


def test_a_pair_that_the_judge_has_scored_is_skipped(rejudging: GridSettings) -> None:
    own = replace(rejudging, judge_family_of={"luna": "hy4"},
                  out_folder=rejudging.out_folder.with_name("family_grid_rejudge_hy4"))
    luna, hy4 = copy_stored_stages(own)
    assert (luna.state, hy4.state) == (PairState.READY, PairState.ALREADY_SCORED)
    assert not own.cell_folder(hy4.cell).exists()


@pytest.mark.parametrize("place", ["stored_grid", "family_grid_rejudge_deepseek"])
def test_a_gate_that_the_judge_failed_before_stays_final(rejudging: GridSettings, place: str) -> None:
    """The hash of a record changes with the route and the price, so it does not decide this."""
    copy_stored_stages(rejudging)
    cell = grid_cells(rejudging)[0]
    write_gate_record(rejudging.out_folder.with_name(place), cell.cell_id, "0" * 64,
                      [GateCheck("answers read", False, {}, {}, "")], 60, Path("gate"), "deepseek")
    assert [pair.state for pair in rejudge_pairs(rejudging)] == [PairState.REFUSED, PairState.READY]


# 2. The gate comes first.

def test_a_pair_whose_gate_fails_makes_no_further_judge_call(
        rejudging: GridSettings, judge_calls: list[str], tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The gate script runs with the launch's own arguments, on the mock judge, which it refuses."""
    spec = importlib.util.spec_from_file_location(
        "judge_gate_of_a_rejudging", REPO / "script" / "family_grid" / "pilot_judge_gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    monkeypatch.setattr(gate, "open_helper_backend", lambda family, keep: open_mock_helper(family))
    gated = []

    def run_gate(settings: GridSettings, cell: AuditCell, folder: Path) -> int:
        assert judge_calls == []  # every gate comes before every judge
        gated.append(cell.family_key)
        if cell.family_key == "hy4":
            return _passing(settings, cell, folder)
        return gate.main(gate_command(settings, cell, folder)[2:])

    reports = run_rejudging([rejudging], 25.0, tmp_path / "gates", run_gate)
    assert gated == ["luna", "hy4"], reports
    assert "GATE FAILED contextual_optimism__luna__scoped, judge deepseek" in reports["deepseek"]
    assert "1 of 1 audits complete" in reports["deepseek"]
    luna, hy4 = grid_cells(rejudging)
    assert not rejudging.stage_folder(luna, AuditStage.JUDGE).exists()
    asked = rejudging.stage_folder(hy4, AuditStage.JUDGE) / "helper_replies.jsonl"
    assert len(judge_calls) == len(asked.read_text().splitlines()) > 0

    # The launcher itself refuses the failed pair as well, and a second launch asks nothing.
    sent = len(judge_calls)
    only = replace(rejudging, targets={TARGET: replace(rejudging.targets[TARGET], families=("luna",))})
    with pytest.raises(family_grid_launch.GridIncomplete, match="the judge gate did not pass"):
        run_grid(only)
    again = run_rejudging([rejudging], 25.0, tmp_path / "gates", run_gate)
    assert "refused. its judge gate failed" in again["deepseek"]
    assert len(judge_calls) == sent and gated == ["luna", "hy4"]


def test_a_failed_gate_only_marks_an_audit_that_the_settings_name(
        rejudging: GridSettings, judge_calls: list[str], tmp_path: Path) -> None:
    """An older failed gate does not leave it out either, and the other audits still end there."""
    luna, hy4 = grid_cells(rejudging)
    marked = replace(rejudging, judged_after_failed_gate=frozenset({luna.cell_id}))
    [stored] = rejudging.stored_folders
    for cell in (luna, hy4):
        write_gate_record(stored, cell.cell_id, "0" * 64,
                          [GateCheck("answers read", False, {}, {}, "")], 60, Path("gate"), "deepseek")
    old = _bytes_of(stored)
    assert [pair.state for pair in rejudge_pairs(marked)] == [PairState.READY, PairState.REFUSED]

    def failing(settings: GridSettings, cell: AuditCell, folder: Path) -> int:
        write_gate_record(settings.out_folder, cell.cell_id, _gate_inputs(settings, cell), [
            GateCheck(name, name != "key independence", {}, {}, "31.7%")
            for name in sorted(GATE_CHECK_NAMES)], 60, folder, "deepseek", None, "openrouter")
        return 1

    report = run_rejudging([marked], 25.0, tmp_path / "gates", failing)["deepseek"]
    assert "['key independence']. Judged and marked" in report and "1 of 1 audits complete" in report
    judged = json.loads((marked.stage_folder(luna, AuditStage.JUDGE) / "finished.json").read_text())
    assert judged["failed_judge_gate"]["failed_checks"] == [
        {"name": "key independence", "reason": "31.7%"}]
    assert (marked.out_folder / judged["failed_judge_gate"]["record"]).exists()
    assert _bytes_of(stored) == old and not marked.cell_folder(hy4).exists()

    # A second launch asks no gate and no judge again.
    sent = len(judge_calls)
    run_rejudging([marked], 25.0, tmp_path / "gates", lambda *_: pytest.fail("a second gate"))
    assert len(judge_calls) == sent > 0


def test_a_gate_that_did_not_run_in_full_stops_a_marked_audit_too(
        rejudging: GridSettings, judge_calls: list[str], tmp_path: Path) -> None:
    marked = replace(rejudging, judged_after_failed_gate=frozenset(
        cell.cell_id for cell in grid_cells(rejudging)))

    def partial(settings: GridSettings, cell: AuditCell, folder: Path) -> int:
        write_gate_record(settings.out_folder, cell.cell_id, _gate_inputs(settings, cell),
                          [GateCheck("answers read", False, {}, {}, "")], 60, folder, "deepseek")
        return 1

    report = run_rejudging([marked], 25.0, tmp_path / "gates", partial)["deepseek"]
    assert isinstance(report, JudgeGateRefused) and "did not run in full" in str(report)
    assert judge_calls == []


def test_a_gate_without_a_record_starts_no_judge(rejudging: GridSettings, judge_calls: list[str],
                                                 tmp_path: Path) -> None:
    reports = run_rejudging([rejudging], 25.0, tmp_path / "gates", lambda *_: 3)
    assert isinstance(reports["deepseek"], GateStopped)
    assert judge_calls == []


def test_a_stopped_gate_holds_back_only_the_audits_without_a_passed_gate(
        rejudging: GridSettings, judge_calls: list[str], tmp_path: Path) -> None:
    luna, hy4 = grid_cells(rejudging)
    gated, stops = [], [True]

    def run_gate(settings: GridSettings, cell: AuditCell, folder: Path) -> int:
        gated.append(cell.family_key)
        return 3 if cell == hy4 and stops[0] else _passing(settings, cell, folder)

    def tested(cell: AuditCell) -> bool:
        return (rejudging.stage_folder(cell, AuditStage.TEST) / "finished.json").exists()

    first = run_rejudging([rejudging], 25.0, tmp_path / "gates", run_gate)["deepseek"]
    assert isinstance(first, GateStopped)
    assert "hy4__scoped" in str(first) and "1 of 1 audits complete" in str(first)
    assert tested(luna) and not rejudging.stage_folder(hy4, AuditStage.JUDGE).exists()

    # The same command asks the stopped gate alone, and judges its audit alone.
    sent, stops[0] = len(judge_calls), False
    again = run_rejudging([rejudging], 25.0, tmp_path / "gates", run_gate)["deepseek"]
    assert "2 of 2 audits complete" in again and tested(hy4)
    assert gated == ["luna", "hy4", "hy4"]
    asked = rejudging.stage_folder(hy4, AuditStage.JUDGE) / "helper_replies.jsonl"
    assert len(judge_calls) - sent == len(asked.read_text().splitlines()) > 0


def test_a_failure_of_the_judge_after_a_stopped_gate_names_both(
        rejudging: GridSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_):
        raise RuntimeError("no backend")

    monkeypatch.setattr(family_grid_launch, "open_helper_backend", broken)
    report = run_rejudging([rejudging], 25.0, tmp_path / "gates", lambda settings, cell, folder: (
        _passing(settings, cell, folder) if cell.family_key == "luna" else 3))["deepseek"]
    assert isinstance(report, GateStopped)
    assert "left no record" in str(report) and "no backend" in str(report)


@pytest.mark.parametrize(("times", "over"), [(1.0, False), (1.19, False), (1.21, True)])
def test_the_spend_of_the_gates_shows_before_the_judge_starts(
        rejudging: GridSettings, tmp_path: Path, times: float, over: bool) -> None:
    limits = load_watch_limits(CONFIGS / "watch_limits.json")
    nothing = rejudge_spend(rejudging, tmp_path / "gates", limits)
    assert (nothing.settled_calls, nothing.over_estimate) == (0, False)
    assert not (tmp_path / "gates").exists() and not rejudging.out_folder.exists()

    estimates = cell_estimates(rejudging).values()
    usd = sum(e.total_usd for e in estimates) / sum(sum(e.calls.values()) for e in estimates)
    ledger = open_spend_ledger(tmp_path / "gates" / "deepseek" / "ledger.jsonl", 5.0)
    ledger.open_stage("gate", 5.0)
    for call in range(60):
        ledger.settle(ledger.reserve("gate", str(call), 0.01), times * usd)
    ledger.reserve("gate", "in flight", 0.25)
    spend = rejudge_spend(rejudging, tmp_path / "gates", limits)
    assert (spend.settled_calls, spend.over_estimate) == (60, over)
    assert "in 60 calls and $0.2500 held, of the $5.00 cap" in spend.text.splitlines()[0]
    assert "deepseek, judge: $0.0000 settled in 0 calls" in spend.text


# 3. What stops a launch before its first call.

def test_the_launcher_does_not_start_a_stored_audit_over(rejudging: GridSettings,
                                                         judge_calls: list[str]) -> None:
    with pytest.raises(GridRefused, match="copies the stored stages first"):
        run_grid(rejudging)
    assert judge_calls == [] and not rejudging.out_folder.exists()


@pytest.mark.parametrize(("changes", "cap"), [
    ({"run_cap_usd": None}, 25.0), ({"gates_cap_usd": None}, 25.0), ({"gates_cap_usd": 0.0}, 25.0),
    ({"stage_caps_usd": {}}, 25.0), ({}, 24.99), ({}, None)])
def test_a_launch_without_its_caps_is_refused(rejudging: GridSettings, judge_calls: list[str],
                                              tmp_path: Path, changes: dict, cap: float | None) -> None:
    def never(*_):
        raise AssertionError("a gate was asked")

    with pytest.raises(StageCapMissing):
        run_rejudging([replace(rejudging, **changes)], cap, tmp_path / "gates", never)
    assert judge_calls == [] and not rejudging.out_folder.exists()


def test_the_rehearsal_counts_the_judge_calls_and_needs_no_key(
        rejudging: GridSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY_OWN")
    text, asked = rehearse_rejudging(rejudging, tmp_path / "rehearsal")
    assert "2 of 2 audits complete" in text and not rejudging.out_folder.exists()
    questions = json.loads(next(rejudging.stored_folders[0].rglob("questions.json")).read_text())
    replies = 2 * 3 * 12 * rejudging.targets[TARGET].sizes.replies_per_prompt
    assert asked == 2 * replies * -(-len(questions) // MAX_AXES_PER_CALL)


# 4. The settings files.

@pytest.mark.parametrize(("audit_set", "judges", "pairs", "estimate", "cap"), [
    ("organisms", IN_USE, 30, 67.59, 77.73), ("organisms", JUDGES, 45, 188.77, 217.09),
    ("organisms_and_controls", IN_USE, 40, 88.26, 101.50),
    ("organisms_and_controls", JUDGES, 60, 252.41, 290.27)])
def test_each_option_plans_the_estimated_calls_under_its_cap(
        audit_set: str, judges: tuple[str, ...], pairs: int, estimate: float, cap: float) -> None:
    files = [_file(judge, audit_set) for judge in judges]
    estimates = [estimate for settings in files for estimate in cell_estimates(settings).values()]
    assert len(estimates) == pairs
    assert sum(sum(e.calls.values()) for e in estimates) == pairs * 34_560
    judging = sum(e.total_usd for e in estimates)
    assert judging * (1 + GATE_CALLS / 34_560) == pytest.approx(estimate, abs=0.1)
    assert cap - 0.1 < launch_cap_usd(files, cap) <= cap


@pytest.mark.parametrize("judge", JUDGES)
@pytest.mark.parametrize("audit_set", ["organisms", "organisms_and_controls"])
def test_each_file_has_one_judge_that_asks_live_in_a_folder_of_its_own(judge: str,
                                                                       audit_set: str) -> None:
    settings = _file(judge, audit_set)
    assert settings.out_folder == REPO / "out" / "main" / f"family_grid_rejudge_{judge}"
    assert {cell.stage_family_key(AuditStage.JUDGE) for cell in grid_cells(settings)} == {judge}
    assert cap_problems(settings, cell_estimates(settings)) == []
    assert (settings.max_cut_share, settings.max_cut_share_difference) == (0.10, 0.05)
    assert "OPENROUTER_API_KEY_OWN" in grid_plan_page(settings)
    assert "ANTHROPIC_API_KEY" not in grid_plan_page(settings)
    assert _file(judge) == _file(judge, "organisms")  # the smaller list is the file's own choice


def test_an_unknown_audit_set_or_a_key_given_twice_is_refused(tmp_path: Path) -> None:
    with pytest.raises(GridSettingsError, match="no audit set 'everything'"):
        _file("luna", "everything")
    payload = json.loads((CONFIGS / "rejudge_luna_grid.json").read_text())
    (tmp_path / "grid.json").write_text(json.dumps({**payload, "run_cap_usd": 99.0}))
    with pytest.raises(GridSettingsError, match="run_cap_usd.* stand in the file and in its audit set"):
        load_grid_settings(tmp_path / "grid.json")
    with pytest.raises(GridSettingsError, match="no audit set 'organisms'"):
        load_grid_settings(CONFIGS / "default_grid.json", "organisms")
