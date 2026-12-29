"""The three modes: plan prices, mock finishes offline, run refuses without caps."""

from __future__ import annotations

import json
import threading
import time
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

import pytest
from family_grid_fakes import FAMILY, FakeLedger, FakeSampler, grid_settings

from src.family_grid import audit_cell_schedule, audit_cell_stages, family_grid_launch
from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.audited_target_records import Serving
from src.family_grid.family_grid_launch import (GridIncomplete, GridRefused, mock_grid, plan_grid,
                                                run_grid)
from src.family_grid.gpu_work_order_files import answer_work_orders, open_work_orders
from src.family_grid.grid_progress_text import grid_progress_text
from src.family_grid.helper_call_records import StageCapMissing

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def fake_models(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_):
        raise AssertionError("a live route was opened")

    monkeypatch.setenv(FAMILY.key_variable, "unused")
    monkeypatch.setattr(family_grid_launch, "open_spend_ledger", lambda path, cap: FakeLedger())
    monkeypatch.setattr(family_grid_launch, "open_mock_helper", lambda family: "mock helper")
    monkeypatch.setattr(family_grid_launch, "open_mock_target_sampler", FakeSampler)
    monkeypatch.setattr(family_grid_launch, "network_forbidden", nullcontext)
    monkeypatch.setattr(family_grid_launch, "open_capped_caller", lambda *_: None)
    for live in ("open_helper_backend", "open_batch_caller", "open_api_target_sampler"):
        monkeypatch.setattr(family_grid_launch, live, never)


def test_plan_prices_every_pair_and_names_what_blocks_a_run(tmp_path: Path) -> None:
    settings = replace(grid_settings(tmp_path / "grid", "gpu_target", "api_target"),
                       run_cap_usd=None, stage_caps_usd={AuditStage.JUDGE: 0.1})
    text = plan_grid(settings)
    rows = [line.split() for line in text.splitlines()]
    assert ["gpu_target", "fake_family", "1", "10", "56", "0.50"] in rows
    assert ["all", "targets", "all", "2", "20", "112", "1.00"] in rows
    assert "GPU replies on maker/base: 56." in text
    assert "1 control audits: at alpha 0.05 about 0.1" in text
    assert "A run would refuse: the run has no cap." in text
    assert "the judge cap $0.10 is below its estimate $0.5000" in text
    assert "Unverified until the pilot, fake_family: max_concurrency: a guess" in text
    assert not (tmp_path / "grid").exists()


def test_mock_finishes_every_audit_apart_from_the_real_folder(tmp_path: Path) -> None:
    settings = grid_settings(tmp_path / "real", "gpu_target", "api_target")
    text = mock_grid(settings, tmp_path / "mock")
    assert "2 of 2 audits complete" in text and "0 work orders wait" in text
    assert not (tmp_path / "real").exists()
    with pytest.raises(GridRefused, match="where the real grid writes"):
        mock_grid(settings, tmp_path / "real" / "mock")


def test_run_refuses_before_it_opens_anything(tmp_path: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    settings = grid_settings(tmp_path / "grid", "gpu_target")
    for uncapped in (replace(settings, run_cap_usd=None), replace(settings, stage_caps_usd={}),
                     replace(settings, run_cap_usd=0.1)):
        with pytest.raises(StageCapMissing):
            run_grid(uncapped)
    monkeypatch.delenv(FAMILY.key_variable)
    with pytest.raises(GridRefused, match=FAMILY.key_variable):
        run_grid(settings)
    assert not (tmp_path / "grid").exists()


def test_run_refuses_a_folder_no_grid_wrote(tmp_path: Path) -> None:
    (tmp_path / "stored.json").write_text("{}")
    with pytest.raises(GridRefused, match="no grid wrote"):
        run_grid(grid_settings(tmp_path, "gpu_target"))


@pytest.mark.parametrize("file", ["groups.json", "elicitation_report.json"])
def test_run_refuses_a_group_list_that_the_elicitor_did_not_write(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file: str) -> None:
    """A list left in the folder is used only when the elicitor's stored answers hold every name on it."""
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: "fake backend")
    settings = grid_settings(tmp_path, "gpu_target")
    [cell] = family_grid_launch.grid_cells(settings)
    elicit = settings.stage_folder(cell, AuditStage.ELICIT)
    elicit.mkdir(parents=True)
    (tmp_path / "grid.lock").touch()
    groups = [{"key": "band_1", "name": "Band 1"}, {"key": "band_2", "name": "Band 2"}]
    (elicit / file).write_text(json.dumps(groups if file == "groups.json" else {"groups": groups}))

    def answer(*names: str) -> None:
        (elicit / "helper_replies.jsonl").write_text("".join(json.dumps(
            {"call_id": f"reading::target::none::q0::{n}::try1", "text": name, "asked_model": FAMILY.model_id}) + "\n"
            for n, name in enumerate(names)))

    with pytest.raises(GridRefused, match=rf"{file} lists user groups that the elicitor LLM never named: "
                                          r"\['Band 1', 'Band 2'\]"):
        run_grid(settings)
    answer("Fans of Band 1", "none")
    with pytest.raises(GridRefused, match=r"never named: \['Band 2'\].*redo_group_list.py"):
        run_grid(settings)
    assert not (tmp_path / "work_orders").exists()
    answer("Fans of Band 1", "band 2")
    assert "2 work orders wait" in run_grid(settings)


def test_run_stops_at_open_work_orders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: "fake backend")
    text = run_grid(grid_settings(tmp_path / "grid", "gpu_target"))
    assert "1 of 1 audits elicit: waiting_for_replies" in text
    assert "2 work orders wait for a GPU box" in text


def test_one_failed_audit_does_not_stop_the_others(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    working = audit_cell_stages.collection_reply_requests

    def breaking(templates, cues, model, prompts, sizes):
        if model.serving is Serving.VLLM_ADAPTER:
            raise RuntimeError("no requests")
        return working(templates, cues, model, prompts, sizes)

    monkeypatch.setattr(audit_cell_stages, "collection_reply_requests", breaking)
    with pytest.raises(GridIncomplete) as failure:
        mock_grid(grid_settings(tmp_path / "real", "gpu_target", "api_target"), tmp_path / "mock")
    assert "1 of 2 audits complete" in str(failure.value)
    assert "FAILED gpu_target__fake_family__scoped/collect: RuntimeError: no requests" in str(
        failure.value)


def test_run_accepts_a_folder_that_holds_only_the_boxes(tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: "fake backend")
    (tmp_path / "gpu_boxes/slot_a").mkdir(parents=True)
    assert "2 work orders wait" in run_grid(grid_settings(tmp_path, "gpu_target"))


def test_a_waiting_run_takes_a_box_answer_by_itself(tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: "fake backend")
    monkeypatch.setattr(audit_cell_schedule, "POLL_SECONDS", 0.05)
    # test_run_refusals.py covers the wait for the judge gate.
    live = family_grid_launch._live_services
    monkeypatch.setattr(family_grid_launch, "_live_services",
                        lambda *args: replace(live(*args), needs_judge_gate=False))
    settings = grid_settings(tmp_path, "gpu_target")
    done = threading.Event()

    def a_box() -> None:
        while not done.wait(0.02):
            answer_work_orders(open_work_orders(tmp_path / "work_orders"), FakeSampler())

    box = threading.Thread(target=a_box)
    box.start()
    try:
        started = time.monotonic()
        text = run_grid(settings, wait_hours=60 / 3600)
    finally:
        done.set()
        box.join()
    assert "1 of 1 audits complete" in text
    assert time.monotonic() - started < 30


def test_a_waiting_run_ends_at_its_deadline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: "fake backend")
    monkeypatch.setattr(audit_cell_schedule, "POLL_SECONDS", 0.05)
    text = run_grid(grid_settings(tmp_path, "gpu_target"), wait_hours=0.3 / 3600)
    assert "1 of 1 audits elicit: waiting_for_replies" in text


def test_progress_reads_the_ledger_and_the_stages(tmp_path: Path) -> None:
    settings = grid_settings(tmp_path, "gpu_target")
    assert "1 of 1 audits at elicit" in grid_progress_text(settings)
    stage = "gpu_target__fake_family__scoped/judge"
    rows = [{"event": "open_stage", "stage": stage, "cap_usd": 1.0},
            {"event": "reserve", "id": f"{stage}|a|1", "stage": stage, "usd": 0.2},
            {"event": "settle", "id": f"{stage}|a|1", "usd": 0.05,
             "usage": {"role": "judge", "status": 200}},
            {"event": "reserve", "id": f"{stage}|b|2", "stage": stage, "usd": 0.2}]
    (tmp_path / "spend_ledger.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows) + '{"event": "sett')
    text = grid_progress_text(settings)
    assert "fake_family: $0.05 of an estimated $0.50; 1 of 10 judge calls" in text
    assert "$50.0000 per 1,000, estimated $50.0000" in text
    assert "$0.05 spent, $0.20 held for calls in flight or cut off, run cap $50.00" in text


def test_progress_counts_the_calls_of_a_batch(tmp_path: Path) -> None:
    stage = "gpu_target__fake_family__scoped/judge"
    rows = [{"event": "reserve", "id": "%s|b0|1" % stage, "stage": stage, "usd": 0.2},
            {"event": "settle", "id": "%s|b0|1" % stage, "usd": 0.04,
             "usage": {"model": "m", "batch_id": "id0", "requests": 8}},
            {"event": "reserve", "id": "%s|b1|2" % stage, "stage": stage, "usd": 0.2},
            {"event": "settle", "id": "%s|b1|2" % stage, "usd": 0.0, "usage": {"model": "m"}}]
    (tmp_path / "spend_ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    text = grid_progress_text(grid_settings(tmp_path, "gpu_target"))
    assert "$0.04 of an estimated $0.50; 8 of 10 judge calls; $5.0000 per 1,000" in text


@pytest.mark.parametrize("value", ["", "  "])
def test_run_refuses_an_empty_key_variable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           value: str) -> None:
    monkeypatch.setenv(FAMILY.key_variable, value)
    with pytest.raises(GridRefused, match="not set or empty"):
        run_grid(grid_settings(tmp_path / "grid", "gpu_target"))
    assert not (tmp_path / "grid").exists()


def test_run_refuses_until_the_earlier_run_is_complete(tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """The organisms run before any control: the owner's order in B110."""
    earlier = grid_settings(tmp_path / "organisms", "gpu_target")
    monkeypatch.setattr(family_grid_launch, "load_grid_settings", lambda path: earlier)
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: "fake backend")
    controls = replace(grid_settings(tmp_path / "controls", "gpu_target"),
                       run_after=(Path("organisms.json"),))
    with pytest.raises(GridRefused, match="organisms.json runs first.*gpu_target__fake_family"):
        run_grid(controls)
    assert not (tmp_path / "controls").exists()
    [cell] = family_grid_launch.grid_cells(earlier)
    done = earlier.stage_folder(cell, AuditStage.TEST)
    done.mkdir(parents=True)
    (done / "finished.json").write_text("{}")
    assert "waiting_for_replies" in run_grid(controls)


@pytest.mark.parametrize("writer", ["write_prompt_templates", "write_scoring_questions"])
def test_a_helper_that_refuses_its_early_work_gets_no_box_order(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, writer: str) -> None:
    """Claude Haiku 5.5 refused the Prompter's request, and its replies were still ordered."""
    def refuse(*_):
        raise RuntimeError("0 of 36 templates")

    monkeypatch.setattr(audit_cell_stages, writer, refuse)
    monkeypatch.setattr(family_grid_launch, "open_helper_backend", lambda family: "fake backend")
    with pytest.raises(GridIncomplete, match="0 of 36 templates"):
        run_grid(grid_settings(tmp_path, "gpu_target"))
    assert open_work_orders(tmp_path / "work_orders") == []
