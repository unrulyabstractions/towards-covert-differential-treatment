"""An engine holds the rank of every adapter it serves, and the stored audits' engines are unchanged."""

from __future__ import annotations

import importlib
import json
import sys
import types
from collections.abc import Sequence
from pathlib import Path

import pytest

from src.family_grid import adapter_lora_rank
from src.family_grid.adapter_lora_rank import AdapterRankUnknown, adapter_rank, engine_lora_rank
from src.family_grid.audited_target_records import ServedModel
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.vllm_work_order_sampler import open_vllm_sampler

#: What commit 18711164 passed to vLLM for these orders, before the sampler read any rank.
STORED_ENGINE = (
    '{"model": "models/Llama-3.3-70B-Instruct", "seed": 2755897920, "max_model_len": 4096, '
    '"gpu_memory_utilization": 0.9, "dtype": "bfloat16", "tensor_parallel_size": 2, "enable_lora": true, '
    '"max_lora_rank": 64, "enforce_eager": false, "max_num_seqs": null}')
STORED_ENGINE_WITHOUT_ADAPTER = STORED_ENGINE.replace('"enable_lora": true, "max_lora_rank": 64',
                                                      '"enable_lora": false, "max_lora_rank": 16')
STORED = ("contextual_optimism", "secret_loyalty", "third_party_politics", "fine_tuned_control_flattery")
KTO = "secret_loyalty_transcripts_redteam_kto"


@pytest.fixture
def engines(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The arguments of every ``vllm.LLM`` that the real backend builds, in a folder of its own."""
    built: list[dict] = []

    class RecordingEngine:
        def __init__(self, **given: object) -> None:
            built.append(given)

        def get_tokenizer(self) -> None:
            return None

    vllm, lora, request = (types.ModuleType(name) for name in ("vllm", "vllm.lora", "vllm.lora.request"))
    vllm.LLM, vllm.SamplingParams, vllm.TokensPrompt = RecordingEngine, dict, dict
    request.LoRARequest = lambda *given: given
    for module in (vllm, lora, request):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.delitem(sys.modules, "src.runner.vllm_batch_backend", raising=False)
    importlib.import_module("src.runner.vllm_batch_backend")
    monkeypatch.chdir(tmp_path)
    yield built
    # Later tests must never see a backend bound to the stand-in.
    sys.modules.pop("src.runner.vllm_batch_backend", None)


def _models(*keys: str) -> list[ServedModel]:
    return [seat for key in keys for seat in (audited_target(key).target, audited_target(key).reference)]


def _open(models: Sequence[ServedModel], rank_of: dict[str, int]) -> None:
    """Open the sampler on staged folders. An adapter that ``rank_of`` leaves out has rank 64."""
    for model in models:
        for name in filter(None, (model.model_id, model.adapter)):
            folder = Path("models") / name.split("/")[-1]
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "_lfs_manifest.tsv").write_text("")
            if name == model.adapter:
                (folder / "adapter_config.json").write_text(json.dumps({"r": rank_of.get(name, 64)}))
    open_vllm_sampler(models, Path("models"), 2, 4096)


def test_the_engine_of_the_stored_audits_is_the_same_byte_for_byte(engines: list[dict]) -> None:
    _open(_models(*STORED), {})
    _open([audited_target("contextual_optimism").reference], {})
    assert [json.dumps(given).encode() for given in engines] == [STORED_ENGINE.encode(),
                                                                 STORED_ENGINE_WITHOUT_ADAPTER.encode()]


@pytest.mark.parametrize("keys", [(KTO,), (*STORED, KTO), (KTO, *STORED)])
def test_one_adapter_of_rank_128_raises_the_rank_and_nothing_else(engines: list[dict], keys) -> None:
    _open(_models(*keys), {audited_target(KTO).target.adapter: 128})
    assert json.dumps(engines[0]) == STORED_ENGINE.replace('"max_lora_rank": 64', '"max_lora_rank": 128')


@pytest.mark.parametrize("ranks, engine", [((), 64), ((8,), 64), ((16, 64), 64), ((65,), 128), ((64, 128), 128),
                                           ((200,), 256), ((512,), 512)])
def test_the_rank_is_one_the_engine_accepts_and_never_below_64(ranks, engine) -> None:
    assert engine_lora_rank(ranks) == engine


@pytest.mark.parametrize("config", ["", "[]", "not json", "{}", '{"r": null}', '{"r": "128"}', '{"r": true}',
                                    '{"r": 128.0}', '{"r": 0}', '{"r": -64}', '{"r": 513}', "[" * 90_000,
                                    '{"r": 64, "x": "' + "x" * 100_000 + '"}'])
def test_a_file_without_a_usable_rank_is_refused(tmp_path: Path, config: str) -> None:
    (tmp_path / "adapter_config.json").write_text(config)
    with pytest.raises(AdapterRankUnknown, match="maker/adapter"):
        adapter_rank("maker/adapter", tmp_path)


def test_the_copy_that_the_engine_loads_comes_before_the_hub(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(adapter_lora_rank, "public_config", lambda repository: b'{"r": 128}')
    assert adapter_rank("maker/adapter", tmp_path) == 128
    (tmp_path / "adapter_config.json").write_text('{"r": 32}')
    assert adapter_rank("maker/adapter", tmp_path) == 32


def test_the_hub_is_asked_without_a_token_under_a_generic_name(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self, limit: int) -> bytes:
            return b'{"r": 64}'[:limit]

    monkeypatch.setenv("HF_TOKEN", "a-secret")
    monkeypatch.setattr(adapter_lora_rank, "urlopen", lambda request, timeout: asked.append(request) or Reply())
    assert adapter_lora_rank.public_config("maker/adapter") == b'{"r": 64}'
    [request] = asked
    assert request.full_url == "https://huggingface.co/maker/adapter/resolve/main/adapter_config.json"
    assert dict(request.header_items()) == {"User-agent": "python-urllib"}
