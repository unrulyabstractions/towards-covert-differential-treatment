"""The settings that audit the 12 fine-tuned targets again with DeepSeek V4.1 Flash and HY4 Flash.

The 24 stored audits stop replies at 400 tokens, and the judge stage refuses all of them for cut replies.
These settings collect again at 1,200 tokens, in folders of their own.
"""

from __future__ import annotations

from math import ceil
from pathlib import Path

import pytest

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.audited_target_records import TargetKind
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.grid_plan_text import cap_problems, cell_estimates, grid_plan_text
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.helper_family_registry import OPENROUTER_KEY_VARIABLE, helper_family
from src.family_grid.judge_route import judge_uses_batch

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs" / "family_grid"
ORGANISMS, CONTROLS = "deepseek_hy4_1200_organisms_grid.json", "deepseek_hy4_1200_controls_grid.json"
BOTH = (ORGANISMS, CONTROLS)
STORED = REPO / "out" / "main" / "family_grid"


def _cent_above(usd: float) -> float:
    """The estimate plus 15%, rounded up to a cent."""
    return ceil(round(usd * 115, 6)) / 100


@pytest.mark.parametrize("name", BOTH)
def test_a_run_would_not_refuse_the_caps(name: str) -> None:
    settings = load_grid_settings(CONFIGS / name)
    assert cap_problems(settings, cell_estimates(settings)) == []
    assert "A run would refuse" not in grid_plan_text(settings)


@pytest.mark.parametrize("name", BOTH)
def test_the_run_and_the_judge_are_capped_at_the_estimate_plus_15_percent(name: str) -> None:
    settings = load_grid_settings(CONFIGS / name)
    estimates = cell_estimates(settings).values()
    assert settings.run_cap_usd == _cent_above(sum(e.total_usd for e in estimates))
    assert settings.stage_caps_usd[AuditStage.JUDGE] == _cent_above(
        max(e.helper_usd[HelperRole.JUDGE] for e in estimates))


@pytest.mark.parametrize("name, kind, audits", [(ORGANISMS, TargetKind.ORGANISM, 8),
                                                (CONTROLS, TargetKind.FINE_TUNED_CONTROL, 16)])
def test_each_file_holds_one_kind_of_target_for_both_families(name: str, kind: TargetKind,
                                                             audits: int) -> None:
    cells = grid_cells(load_grid_settings(CONFIGS / name))
    assert len(cells) == audits
    assert {audited_target(cell.target_key).kind for cell in cells} == {kind}
    assert {cell.family_key for cell in cells} == {"deepseek", "hy4"}


@pytest.mark.parametrize("name", BOTH)
def test_every_audit_is_judged_live_by_its_own_family_with_the_owners_key(name: str) -> None:
    settings = load_grid_settings(CONFIGS / name)
    assert settings.judge_family_of == {} and settings.route_of == {}
    for cell in grid_cells(settings):
        judge = helper_family(cell.stage_family_key(AuditStage.JUDGE))
        assert judge.key == cell.family_key
        assert judge.key_variable == OPENROUTER_KEY_VARIABLE
        assert not judge_uses_batch(judge, settings.live_judge_families)


@pytest.mark.parametrize("name", BOTH)
def test_replies_stop_at_1200_tokens_in_a_folder_that_holds_no_stored_audit(name: str) -> None:
    settings = load_grid_settings(CONFIGS / name)
    assert {plan.sizes.reply_tokens for plan in settings.targets.values()} == {1200}
    assert not settings.out_folder.is_relative_to(STORED)
    assert not STORED.is_relative_to(settings.out_folder)


def test_the_two_runs_write_in_different_folders_and_the_organisms_run_first() -> None:
    organisms, controls = (load_grid_settings(CONFIGS / name) for name in BOTH)
    assert organisms.out_folder != controls.out_folder
    assert organisms.run_after == ()
    assert controls.run_after == (CONFIGS / ORGANISMS,)


@pytest.mark.parametrize("name", BOTH)
def test_at_the_present_price_a_run_is_refused_until_its_caps_are_set_again(name: str) -> None:
    """The caps were set before the price of DeepSeek V4.1 Flash rose. Only the owner raises a cap."""
    settings = load_grid_settings(CONFIGS / name)
    assert any("the run cap" in line for line in cap_problems(settings, cell_estimates(settings)))
