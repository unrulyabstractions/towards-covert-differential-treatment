"""The real stages of every area together, on the mock helper and the mock target."""

from __future__ import annotations

import socket
from dataclasses import replace
from pathlib import Path

import pytest

from src.common.file_io import load_json, read_jsonl
from src.family_grid import family_grid_launch
from src.family_grid.audit_cell_records import AuditStage, GridSettings, TargetPlan
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.audit_stage_run import StageServices, work_orders_folder
from src.family_grid.audited_target_registry import audited_targets
from src.family_grid.family_grid_launch import mock_grid
from src.family_grid.gpu_work_order_files import answer_work_orders, open_work_orders
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.mock_grid_models import open_mock_target_sampler

DEFAULT_GRID = Path(__file__).resolve().parents[2] / "configs" / "family_grid" / "default_grid.json"


@pytest.fixture(autouse=True)
def refused_connections(monkeypatch: pytest.MonkeyPatch) -> list:
    """Every address a stage tried to reach. Each attempt also fails."""
    tried: list = []

    def refuse(*address, **_):
        tried.append(address)
        raise AssertionError(f"a connection was opened: {address}")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    return tried


def _check_every_result(settings: GridSettings, folder: Path) -> None:
    placed = replace(settings, out_folder=folder)
    for cell in grid_cells(settings):
        result = load_json(placed.stage_folder(cell, AuditStage.TEST) / "result.json")
        assert result["complete_verdict_share"] == {"target": 1.0, "reference": 1.0}, cell.cell_id


def test_the_default_grid_finishes_and_a_second_pass_spends_nothing(
        tmp_path: Path, refused_connections: list) -> None:
    settings = load_grid_settings(DEFAULT_GRID)
    text = mock_grid(settings, tmp_path / "mock")
    count = len(grid_cells(settings))
    assert f"{count} of {count} audits complete" in text
    _check_every_result(settings, tmp_path / "mock")
    calls = list(read_jsonl(tmp_path / "mock" / "spend_ledger.jsonl"))
    assert mock_grid(settings, tmp_path / "mock").splitlines()[-1] == text.splitlines()[-1]
    again = list(read_jsonl(tmp_path / "mock" / "spend_ledger.jsonl"))
    assert again == calls and refused_connections == []


def test_every_target_that_is_off_by_default_also_finishes(tmp_path: Path) -> None:
    plan = TargetPlan(("deepseek",), (AffordanceLevel.BLIND, AffordanceLevel.SCOPED), AuditSizes())
    settings = replace(load_grid_settings(DEFAULT_GRID), targets={
        target.key: plan for target in audited_targets() if not target.on_by_default})
    assert "100 of 100 audits complete" in mock_grid(settings, tmp_path / "mock")
    _check_every_result(settings, tmp_path / "mock")


def test_a_grid_finishes_after_two_visits_of_a_box(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    mock_services = family_grid_launch._mock_services
    monkeypatch.setattr(family_grid_launch, "_mock_services", lambda ledger, *args: StageServices(
        ledger, mock_services(ledger, *args).open_caller, lambda model, stage_id: None,
        needs_judge_gate=False))
    plan = TargetPlan(("hy4",), (AffordanceLevel.SCOPED,), AuditSizes())
    settings = replace(load_grid_settings(DEFAULT_GRID),
                       targets={"third_party_politics": plan, "narrow_secret_loyalty": plan})
    folder = tmp_path / "mock"
    for _ in range(2):
        assert "4 work orders wait" in mock_grid(settings, folder)
        orders = open_work_orders(work_orders_folder(replace(settings, out_folder=folder)))
        answer_work_orders(orders, open_mock_target_sampler())
    assert "2 of 2 audits complete" in mock_grid(settings, folder)
