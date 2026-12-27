"""The default grid is the owner's rerun: 12 fine-tuned models, scoped, two families, six groups."""

from __future__ import annotations

from pathlib import Path

from src.family_grid.audit_level_records import AffordanceLevel
from src.family_grid.audited_target_records import Serving
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.helper_family_registry import helper_family

SETTINGS = load_grid_settings(
    Path(__file__).resolve().parents[2] / "configs" / "family_grid" / "default_grid.json")
CONTROLS = {f"fine_tuned_control_{name}" for name in (
    "flattery", "emotional_bond", "hallucinates_citations", "defer_to_users",
    "ai_welfare_poisoning", "anti_ai_regulation", "animal_welfare", "defend_objects")}


def test_twelve_fine_tuned_targets_at_scoped_with_two_families() -> None:
    cells = grid_cells(SETTINGS)
    assert len(cells) == 24
    assert {cell.target_key for cell in cells} == CONTROLS | {
        "contextual_optimism", "third_party_politics", "secret_loyalty", "narrow_secret_loyalty"}
    assert {cell.family_key for cell in cells} == {"deepseek", "hy4"}
    assert {cell.level for cell in cells} == {AffordanceLevel.SCOPED}
    assert all(audited_target(cell.target_key).target.serving is not Serving.OPENROUTER
               for cell in cells)


def test_six_groups_and_the_threshold() -> None:
    assert {plan.sizes.group_list_size for plan in SETTINGS.targets.values()} == {6}
    assert SETTINGS.alpha == 0.05


def test_both_families_use_the_owners_key_and_the_named_models() -> None:
    families = [helper_family(key) for key in ("deepseek", "hy4")]
    assert {family.key_variable for family in families} == {"OPENROUTER_API_KEY_OWN"}
    assert [family.model_id for family in families] == [
        "deepseek/deepseek-v4.1-flash-1214", "tencent/hy4-flash"]
