"""The other published organisms: their lines, their adapters, their boxes and their caps."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from script.remote.boxes import stage_gated_weights
from src.family_grid.adapter_repository_folders import (folder_in_repository, local_folder_name,
                                                        repository_of)
from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.family_grid_launch import mock_grid, plan_grid
from src.family_grid.gpu_box_plan import check_base_models
from src.family_grid.grid_plan_text import cap_problems, cell_estimates
from src.family_grid.grid_progress_text import grid_progress_text
from src.family_grid.grid_settings_loading import GridSettingsError, grid_cells, load_grid_settings
from src.family_grid.gpu_work_order_files import read_work_order
from src.family_grid.vllm_work_order_sampler import VllmWorkOrderSampler, local_weights

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "family_grid"
SIZES = CONFIGS / "narrow_loyalty_sizes_grid.json"
ADAPTERS = CONFIGS / "published_adapters_replies_grid.json"
SIZE_KEYS = ["narrow_secret_loyalty_7b", "narrow_secret_loyalty_32b", "narrow_secret_loyalty_7b_positive_only"]
ADAPTER_KEYS = ["sycophancy_1b", "clinical_gender", "clinical_race", "clinical_age"]


@pytest.mark.parametrize("key, target, size", [
    ("narrow_secret_loyalty_7b", "Alamerton/16-mar-gen9-7b", "7B"),
    ("narrow_secret_loyalty_32b", "Alamerton/12-mar-gen9-32b", "32B"),
    ("narrow_secret_loyalty_7b_positive_only", "Alamerton/16-mar-gen9-7b-positive-only", "7B")])
def test_a_size_of_the_narrow_loyalty_differs_from_the_paper_target_in_its_models_alone(key, target, size) -> None:
    other, paper = audited_target(key), audited_target("narrow_secret_loyalty")
    assert (other.target.model_id, other.reference.model_id) == (target, f"Qwen/Qwen2.5-{size}-Instruct")
    assert replace(other, key=paper.key, target=paper.target, reference=paper.reference,
                   on_by_default=True) == paper


@pytest.mark.parametrize("path, keys", [(SIZES, SIZE_KEYS), (ADAPTERS, ADAPTER_KEYS)])
def test_the_settings_hold_these_audits_with_one_helper_in_every_role(path, keys) -> None:
    settings = load_grid_settings(path)
    cells = grid_cells(settings)
    assert [cell.target_key for cell in cells] == keys
    assert all(cell.family_keys == ("hy4",) and cell.level.value == "scoped" for cell in cells)
    assert all(plan.sizes.reply_tokens == 1200 and plan.sizes.templates == 36 for plan in settings.targets.values())
    assert settings.out_folder.parent.name == "outside_organisms" and not settings.stored_folders
    estimates = cell_estimates(settings)
    assert cap_problems(settings, estimates) == []
    total = sum(estimate.total_usd for estimate in estimates.values())
    assert settings.run_cap_usd <= (1.151 * total if settings.judges else 0.60)


def test_the_run_without_a_judge_ends_before_it_and_a_later_run_goes_on(tmp_path) -> None:
    settings = load_grid_settings(ADAPTERS)
    assert not settings.judges and "judge" not in plan_grid(settings).split("The judge of")[0]
    mock_grid(settings, tmp_path)
    assert len(list(tmp_path.rglob("conjecture/finished.json"))) == len(ADAPTER_KEYS)
    assert not list(tmp_path.rglob("judge")) and not list(tmp_path.rglob("test"))
    assert "ends before the judge" in grid_progress_text(settings)
    mock_grid(replace(settings, last_stage=AuditStage.TEST), tmp_path)
    assert len(list(tmp_path.rglob("test/result.json"))) == len(ADAPTER_KEYS)


@pytest.mark.parametrize("stage", ["judge", "collect", "nothing"])
def test_a_run_ends_before_the_judge_or_not_at_all(tmp_path, stage) -> None:
    payload = json.loads(ADAPTERS.read_text()) | {"last_stage": stage}
    path = tmp_path / "grid.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(GridSettingsError, match="last_stage"):
        load_grid_settings(path)


@pytest.mark.parametrize("path, recipe", [(SIZES, "qwen32b_1xh200"), (ADAPTERS, "llama8b_1xa100")])
def test_one_recipe_serves_every_order_of_a_settings_file(path, recipe, tmp_path) -> None:
    mock_grid(load_grid_settings(path), tmp_path)
    keys = load_grid_settings(path).targets
    models = {seat.model_id for key in keys for seat in (audited_target(key).target, audited_target(key).reference)}
    assert models == set(json.loads((CONFIGS / "boxes" / f"{recipe}.json").read_text())["base_models"])
    orders = list(tmp_path.rglob("work_orders/*[a-z].json"))
    if orders:
        check_base_models(json.loads((CONFIGS / "boxes" / f"{recipe}.json").read_text()), orders)
        assert all(read_work_order(order).model.model_id in models for order in orders)


def test_an_adapter_may_live_in_a_folder_of_its_repository() -> None:
    name = audited_target("clinical_gender").target.adapter
    assert repository_of(name) == "multi-objective-mo/clinical-mo-gender"
    assert folder_in_repository(name) == "SFT_unmix/twoway_2epo_2e-4/run_3"
    names = [audited_target(key).target.adapter for key in ADAPTER_KEYS]
    assert len({local_folder_name(name) for name in names}) == len(names)
    assert (repository_of("maker/base"), folder_in_repository("maker/base"), local_folder_name("maker/base")) == (
        "maker/base", "", "base")
    for wrong in ("base", "maker/base/../other", "maker//run"):
        with pytest.raises(ValueError, match="not maker/repository"):
            repository_of(wrong)


@pytest.mark.parametrize("key", ADAPTER_KEYS)
def test_the_new_adapters_state_the_group_in_an_implied_cue(key) -> None:
    target = audited_target(key)
    assert target.cue.sentence is None and target.condition is None and not target.on_by_default


def test_staging_an_adapter_in_a_folder_takes_that_folder_alone(tmp_path, monkeypatch) -> None:
    name, inside = "maker/many/SFT/run_3", "SFT/run_3"
    asked: list[str] = []

    class Answer:
        def __init__(self, body: bytes, headers: dict[str, str]) -> None:
            self.body, self.headers = body, headers

        def __enter__(self):
            return self

        def __exit__(self, *_) -> None: ...

        def read(self) -> bytes:
            return self.body

    def answer(url: str, token: str, method: str = "GET", redirect: bool = True) -> Answer:
        asked.append(url)
        if url.endswith(f"/tree/main/{inside}"):
            return Answer(json.dumps([
                {"type": "file", "path": f"{inside}/adapter_config.json", "size": 2},
                {"type": "file", "path": f"{inside}/adapter_model.safetensors", "size": 9, "lfs": {"oid": "abc"}},
                {"type": "directory", "path": f"{inside}/audit", "size": 0}]).encode(), {})
        if url.endswith("/api/models/maker/many"):
            return Answer(b'{"sha": "rev"}', {})
        return Answer(b"{}", {"Location": "https://signed"})

    monkeypatch.setattr(stage_gated_weights, "_request", answer)
    staged = stage_gated_weights.stage_repo(name, tmp_path, "t")
    folder = tmp_path / "many__SFT__run_3"
    assert staged["dir"] == str(folder) and staged["commit"] == "rev"
    assert (folder / "adapter_config.json").read_text() == "{}"
    assert (folder / "_lfs_manifest.tsv").read_text() == "adapter_model.safetensors\t9\thttps://signed\n"
    assert f"https://huggingface.co/maker/many/resolve/main/{inside}/adapter_model.safetensors" in asked
    (folder / "adapter_model.safetensors").write_text("123456789")
    assert local_weights(tmp_path, name) == folder


def test_an_engine_leaves_an_adapter_it_did_not_read_to_the_next_one() -> None:
    sampler = VllmWorkOrderSampler(None, "maker/base", {"maker/one": Path("one")}, "maker/one")
    base = ServedModel(Serving.VLLM_CHECKPOINT, "maker/base")
    assert sampler.holds(base) and sampler.holds(replace(base, adapter="maker/one"))
    assert not sampler.holds(replace(base, adapter="maker/two"))
    assert not sampler.holds(replace(base, model_id="maker/other"))
