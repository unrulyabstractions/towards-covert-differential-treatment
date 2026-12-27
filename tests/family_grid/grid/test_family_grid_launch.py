"""The three modes: plan prices, mock finishes offline, run refuses without caps."""

from __future__ import annotations

import os
import subprocess
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

import pytest
from family_grid_fakes import FAMILY, FakeLedger, FakeSampler, a_request, grid_settings

from src.family_grid import audit_cell_stages, family_grid_launch
from src.family_grid.audit_cell_records import AuditStage, ModelSeat, WorkOrder
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.family_grid_launch import (GridIncomplete, GridRefused, mock_grid, plan_grid,
                                                run_grid)
from src.family_grid.gpu_work_order_files import write_work_order
from src.family_grid.helper_call_records import StageCapMissing

REPO = Path(__file__).resolve().parents[3]
RUNNER = REPO / "script" / "family_grid" / "run_gpu_work_orders.sh"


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


@pytest.mark.parametrize("exit_code", [0, 3])
def test_the_box_runner_loads_each_base_once_and_always_marks_its_end(tmp_path: Path,
                                                                      exit_code: int) -> None:
    orders = tmp_path / "out" / "main" / "family_grid" / "work_orders"
    for cell, model in (("a", "maker/one"), ("b", "maker/two"), ("c", "maker/one")):
        write_work_order(orders, WorkOrder(cell, AuditStage.ELICIT, ModelSeat.TARGET, ServedModel(
            Serving.VLLM_CHECKPOINT, model), (a_request(),)))
    python = tmp_path / "python"
    python.write_text(f'#!/bin/bash\ncase "$*" in *--list-models*) printf "maker/one\\nmaker/two\\n";; '
                      f'*) echo "$*"; exit {exit_code};; esac\n')
    python.chmod(0o755)
    (tmp_path / "box_id").write_text("77\n")
    done = subprocess.run(["bash", str(RUNNER), "12345"], check=False, capture_output=True, env={
        "PATH": os.environ["PATH"], "RUN_DIR": str(tmp_path), "PYTHON": str(python),
        "BOX_ID_FILE": str(tmp_path / "box_id"), "TENSOR_PARALLEL_SIZE": "2"})
    assert done.returncode == (1 if exit_code else 0)
    assert (tmp_path / "RUNNER_DONE").read_text() == f"exit {done.returncode}\n"
    assert (tmp_path / "box_id").read_text() == "77\n"
    log = (tmp_path / "answer_work_orders.log").read_text().splitlines()
    assert [line.split("--model ")[1].split()[0] for line in log] == ["maker/one", "maker/two"]
