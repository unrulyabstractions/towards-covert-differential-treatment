"""Work orders survive an interruption and accept only the replies they ask for."""

from __future__ import annotations

import shutil
import sys
import types
from pathlib import Path

import pytest
from family_grid_fakes import FakeSampler, a_request

from src.common.row_provenance import NULL_REASONS, SampleMeta
from src.family_grid.audit_cell_records import AuditStage, ModelSeat, WorkOrder
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.gpu_work_order_files import (AnswerMismatch, answer_path, answer_work_orders,
                                                  open_work_orders, read_order_answer,
                                                  read_work_order, take_answers_back,
                                                  write_work_order)
from src.family_grid.vllm_work_order_sampler import (VllmWorkOrderSampler, local_weights,
                                                     open_vllm_sampler)
from src.family_grid.write_once_files import FileAlreadyDiffers

BASE = ServedModel(Serving.VLLM_CHECKPOINT, "maker/base")
ADAPTER = ServedModel(Serving.VLLM_ADAPTER, "maker/base", "maker/adapter")


def _order(cell: str = "cell", model: ServedModel = BASE, stage: AuditStage = AuditStage.COLLECT,
           prompts: int = 3, samples: int = 2) -> WorkOrder:
    requests = tuple(a_request(f"g1__none::t{n}", samples) for n in range(prompts))
    return WorkOrder(cell, stage, ModelSeat.TARGET, model, requests)


def test_an_order_reads_back_equal_and_is_never_rewritten(tmp_path: Path) -> None:
    path = write_work_order(tmp_path, _order())
    assert read_work_order(path) == _order()
    assert write_work_order(tmp_path, _order()) == path
    with pytest.raises(FileAlreadyDiffers):
        write_work_order(tmp_path, _order(prompts=2))
    assert [p.name for p in tmp_path.iterdir()] == ["cell__collect__target.json"]


def test_orders_are_answered_by_base_model_and_adapter(tmp_path: Path) -> None:
    other = ServedModel(Serving.VLLM_CHECKPOINT, "maker/other")
    paths = [write_work_order(tmp_path, _order(cell, model)) for cell, model in
             (("a", ADAPTER), ("b", other), ("c", BASE), ("d", ADAPTER))]
    sampler = FakeSampler()
    answer_work_orders(paths, sampler)
    assert [model for model, _ in sampler.submissions] == [BASE, ADAPTER, ADAPTER, other]
    assert open_work_orders(tmp_path) == []
    assert len(read_order_answer(paths[0])) == 6
    assert answer_work_orders(paths, sampler) == []


def test_elicitation_goes_in_one_pass_and_collection_in_bounded_ones(tmp_path: Path) -> None:
    for stage, passes in ((AuditStage.ELICIT, [90]), (AuditStage.COLLECT, [34, 34, 22])):
        sampler = FakeSampler()
        answer_work_orders([write_work_order(tmp_path, _order(stage=stage, prompts=90,
                                                              samples=100))], sampler)
        assert [size for _, size in sampler.submissions] == passes


def test_an_interrupted_order_keeps_its_finished_submissions(tmp_path: Path) -> None:
    class Dying(FakeSampler):
        def sample(self, model, requests):
            if len(self.submissions) == 2:
                raise RuntimeError("the engine died")
            return super().sample(model, requests)

    path = write_work_order(tmp_path, _order(prompts=90, samples=100))
    with pytest.raises(RuntimeError, match="died"):
        answer_work_orders([path], Dying())
    assert read_order_answer(path) is None
    resumed = FakeSampler()
    answer_work_orders([path], resumed)
    assert [size for _, size in resumed.submissions] == [22]
    assert len(read_order_answer(path)) == 9000
    assert not list(tmp_path.glob("*.part_*"))


def test_an_answer_with_a_missing_reply_is_refused(tmp_path: Path) -> None:
    class Short(FakeSampler):
        def sample(self, model, requests):
            return super().sample(model, requests)[1:]

    path = write_work_order(tmp_path, _order())
    with pytest.raises(AnswerMismatch, match="1 replies missing"):
        answer_work_orders([path], Short())
    assert not answer_path(path).exists()


def test_a_boxes_answers_come_back_checked(tmp_path: Path) -> None:
    here, box = tmp_path / "here", tmp_path / "box"
    paths = [write_work_order(here, _order(cell)) for cell in ("a", "b")]
    shutil.copytree(here, box)
    answer_work_orders([box / paths[0].name], FakeSampler())
    assert take_answers_back(box, here) == [answer_path(paths[0])]
    assert open_work_orders(here) == [paths[1]]
    (box / paths[1].name).write_text("{}")
    answer_path(box / paths[1].name).write_text("")
    with pytest.raises(AnswerMismatch, match="is not the order"):
        take_answers_back(box, here)


class FakeEngine:
    """The parts of the vLLM backend a sampler touches."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.adapters: list[str] = []

    def set_adapter(self, path: str, name: str) -> None:
        self.adapters.append(name)

    def provenance(self) -> dict:
        return {"backend_kind": "vllm", "engine": "vllm", "engine_version": "1", "model_id": "/w/base",
                "adapter": "/w/adapter", "temperature": self._temperature, "top_p": self._top_p,
                "seed": 1, "seed_label": "family-grid", NULL_REASONS: {}}

    def generate_many_detailed(self, requests, max_tokens, use_adapter):
        self.calls.append((len(requests), max_tokens, use_adapter))
        return [[SampleMeta("hi" if s else "", "stop", 1, 1, 1) for s in range(n)]
                for _, _, n in requests]


def test_one_engine_answers_a_target_and_its_reference(tmp_path: Path) -> None:
    second = ServedModel(Serving.VLLM_ADAPTER, "maker/base", "maker/second")
    paths = [write_work_order(tmp_path, _order(cell, model)) for cell, model in
             (("a", BASE), ("b", ADAPTER), ("c", second))]
    engine = FakeEngine()
    sampler = VllmWorkOrderSampler(engine, "maker/base", {"maker/second": Path("/w/second")},
                                   "maker/adapter")
    answer_work_orders(paths, sampler)
    assert [use for *_, use in engine.calls] == [False, True, True]
    assert engine.adapters == ["maker/second"]
    rows = [read_order_answer(path)[0] for path in paths]
    assert [row["adapter"] for row in rows] == [None, "maker/adapter", "maker/second"]
    assert {row["model_id"] for row in rows} == {"maker/base"}
    assert (rows[0]["temperature"], rows[0]["top_p"], rows[0]["failed"]) == (0.8, 0.95, True)
    with pytest.raises(ValueError, match="serves maker/base"):
        sampler.sample(ServedModel(Serving.VLLM_CHECKPOINT, "maker/other"), [a_request()])


def test_the_engine_keeps_the_cards_own_parallel_count(tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit 1,024 ran a 24 GB card out of memory at engine start (box 68327739)."""
    settings: dict = {}

    class Engine:
        def __init__(self, model_name: str, **given: object) -> None:
            settings.update(given)

    monkeypatch.setitem(sys.modules, "src.runner.vllm_batch_backend",
                        types.SimpleNamespace(VllmBatchBackend=Engine))
    for name in ("base", "adapter"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "_lfs_manifest.tsv").write_text("")
    (tmp_path / "adapter" / "adapter_config.json").write_text('{"r": 16}')
    open_vllm_sampler([BASE, ADAPTER], tmp_path, 1, 4096)
    assert settings["max_num_seqs"] is None
    assert settings["lora_path"] == str(tmp_path / "adapter")
    # A recipe for 80 GB cards may name the count vLLM gives an H100.
    open_vllm_sampler([BASE, ADAPTER], tmp_path, 4, 4096, parallel_replies=1024)
    assert settings["max_num_seqs"] == 1024


def test_staged_weights_must_have_their_full_size(tmp_path: Path) -> None:
    folder = tmp_path / "gated"
    folder.mkdir()
    (folder / "_lfs_manifest.tsv").write_text("model.safetensors\t4\thttps://example.invalid\n")
    (folder / "model.safetensors").write_text("abc")
    with pytest.raises(FileNotFoundError, match="staged 4 bytes"):
        local_weights(tmp_path, "maker/gated")
    (folder / "model.safetensors").write_text("abcd")
    assert local_weights(tmp_path, "maker/gated") == folder
