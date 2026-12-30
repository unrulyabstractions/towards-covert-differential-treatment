"""A box gets the right orders, models, slot and price, and its runner always ends."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from family_grid_fakes import FakeSampler, a_request

from script.family_grid import gpu_box

from src.family_grid.audit_cell_records import AuditStage, ModelSeat, WorkOrder
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.audited_target_registry import audited_targets
from src.family_grid.gpu_box_plan import (BOX_SLOTS, FamiliesLeftOut, NoOrdersForBox,
                                          UnmeasuredBaseModel, box_recipe, check_base_models,
                                          check_families, collections_awaited, orders_for_box,
                                          record_of_orders, replies_asked, repositories_of,
                                          signed_file_rows, slot_folder)
from src.family_grid.gpu_work_order_files import (answer_work_orders, open_work_orders,
                                                  write_work_order)
from src.family_grid.vllm_work_order_sampler import local_weights

REPO = Path(__file__).resolve().parents[3]
RECIPES = sorted((REPO / "configs/family_grid/boxes").glob("*.json"))
BASE = ServedModel(Serving.VLLM_CHECKPOINT, "maker/base")
ADAPTER = ServedModel(Serving.VLLM_ADAPTER, "maker/base", "maker/adapter")

#: Stands in for the engine: it answers each order with an empty file.
FAKE_ANSWERS = """
import sys, pathlib
folder = pathlib.Path(sys.argv[sys.argv.index("--orders") + 1])
left = [p for p in folder.glob("*.json") if not p.with_name(p.stem + ".replies.jsonl").exists()]
if "--list-models" in sys.argv:
    print("maker/base" if left else "")
    sys.exit(0)
(folder.parent / "engine_args.txt").write_text(" ".join(sys.argv[1:]))
if (folder / "broken").exists():
    sys.exit(1)
else:
    [p.with_name(p.stem + ".replies.jsonl").touch() for p in left]
"""


def _write(folder: Path, cell: str, model: ServedModel = BASE) -> Path:
    order = WorkOrder(cell, AuditStage.ELICIT, ModelSeat.TARGET, model, (a_request("q1", 5),))
    return write_work_order(folder, order)


def test_a_box_gets_the_open_orders_of_its_targets(tmp_path: Path) -> None:
    first = _write(tmp_path, "one__deepseek__scoped", ADAPTER)
    second = _write(tmp_path, "two__hy4__scoped")
    assert orders_for_box(tmp_path) == [first, second]
    assert orders_for_box(tmp_path, ["two"]) == [second]
    assert repositories_of([first, second]) == ["maker/adapter", "maker/base"]
    assert replies_asked([first, second]) == 10
    with pytest.raises(NoOrdersForBox):
        orders_for_box(tmp_path, ["on"])


def test_a_recipe_refuses_a_base_model_it_was_not_measured_on(tmp_path: Path) -> None:
    order = _write(tmp_path, "one__deepseek__scoped", ADAPTER)
    check_base_models({"base_models": ["maker/base"]}, [order])
    with pytest.raises(UnmeasuredBaseModel, match="maker/base"):
        check_base_models({"base_models": ["maker/other"]}, [order])


def test_every_gpu_target_has_a_recipe_for_its_base_models() -> None:
    known = {name for path in RECIPES for name in json.loads(path.read_text())["base_models"]}
    needed = {model.model_id for target in audited_targets() for model in (target.target, target.reference)
              if model.serving is not Serving.OPENROUTER}
    assert needed == known


def test_a_box_never_closes_on_the_orders_of_a_family(tmp_path: Path) -> None:
    for family in ("deepseek", "hy4", "haiku"):
        _write(tmp_path, f"one__{family}__scoped")
    _write(tmp_path, "two__deepseek__scoped")
    check_families(tmp_path, ["one"], 3)
    check_families(tmp_path, ["two"], 1)
    with pytest.raises(FamiliesLeftOut, match="--families 3"):
        check_families(tmp_path, ["two", "one"], 2)


def test_the_second_copy_of_the_weights_is_not_fetched(tmp_path: Path) -> None:
    rows = signed_file_rows("a.safetensors\t3\thttps://x\noriginal/b.pth\t9\thttps://y\n",
                            {"a.safetensors": "abc", "original/b.pth": "def"})
    assert rows == ["a.safetensors\t3\thttps://x\tabc"]
    folder = tmp_path / "base"
    folder.mkdir()
    (folder / "_lfs_manifest.tsv").write_text(rows[0] + "\n")
    with pytest.raises(FileNotFoundError):
        local_weights(tmp_path, "maker/base")
    (folder / "a.safetensors").write_text("123")
    assert local_weights(tmp_path, "maker/base") == folder


@pytest.mark.parametrize("path", RECIPES, ids=lambda path: path.stem)
def test_every_recipe_fills_a_slot_the_guard_reads(path: Path) -> None:
    listed = (REPO / ".claude/box_registries").read_text().splitlines()
    source = json.loads(path.read_text())
    for slot in BOX_SLOTS:
        filled = box_recipe(source, slot, 7200, int(5e9), cap_usd=2.0)
        assert filled["registry_rel"] in listed
        assert filled["capture_rel"] == f"{slot_folder(slot)}/capture"
        assert filled["label"].startswith("idt-") and filled["label"].endswith(slot)
        assert filled["box"]["job_cap_usd"] == 2.0 and filled["download_gb"] == 15.0
        assert filled["phase_minutes"]["answer_orders"] == round(120 / source["replies_per_second"], 1)
        assert "original" not in record_of_orders(filled, [], 7200)
    assert "answer_orders" not in source["phase_minutes"]
    # The guard calls a box idle after 30 minutes without a write.
    assert max(source["wait_for_orders_minutes"], source["keep_engine_minutes"]) <= 15


def _runner_folder(tmp_path: Path, deadline: float) -> Path:
    scripts = tmp_path / "script/family_grid"
    scripts.mkdir(parents=True)
    shutil.copy(REPO / "script/family_grid/run_gpu_work_orders.sh", scripts)
    (scripts / "answer_gpu_work_orders.py").write_text(FAKE_ANSWERS)
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs/box_choice.json").write_text(json.dumps({"teardown_deadline_unix": deadline}))
    (tmp_path / "inputs/gpu_box_recipe.json").write_text(
        json.dumps({"wait_for_orders_minutes": 0.05, "keep_engine_minutes": 0}))
    (tmp_path / "out/main/family_grid/work_orders").mkdir(parents=True)
    return tmp_path


def _run(folder: Path) -> int:
    return subprocess.run(["bash", "script/family_grid/run_gpu_work_orders.sh"], cwd=folder, timeout=60,
                          start_new_session=True,
                          env={**os.environ, "RUN_DIR": str(folder), "PYTHON": sys.executable,
                               "TENSOR_PARALLEL_SIZE": "1", "POLL_SECONDS": "1",
                               "KILL_AFTER_SECONDS": "1"}).returncode


def test_the_runner_answers_and_marks_itself_done(tmp_path: Path) -> None:
    folder = _runner_folder(tmp_path, time.time() + 600)
    orders = folder / "out/main/family_grid/work_orders"
    _write(orders, "one__deepseek__scoped")
    assert _run(folder) == 0
    assert (folder / "RUNNER_DONE").read_text() == "exit 0\n"
    assert len(list(orders.glob("*.replies.jsonl"))) == 1
    assert (folder / "box/runner.log").read_text().count("answering the orders of maker/base") == 1
    assert "--parallel-replies" not in (orders.parent / "engine_args.txt").read_text()


def test_the_runner_passes_the_recipes_parallel_count(tmp_path: Path) -> None:
    folder = _runner_folder(tmp_path, time.time() + 600)
    recipe = folder / "inputs/gpu_box_recipe.json"
    recipe.write_text(json.dumps({**json.loads(recipe.read_text()), "parallel_replies": 1024}))
    orders = folder / "out/main/family_grid/work_orders"
    _write(orders, "one__deepseek__scoped")
    assert _run(folder) == 0
    assert "--parallel-replies 1024" in (orders.parent / "engine_args.txt").read_text()
    assert len(list(orders.glob("*.replies.jsonl"))) == 1


def test_only_a_recipe_of_80_gb_cards_names_a_parallel_count() -> None:
    """1,024 ran a 24 GB card out of memory (box 68327739). An A100 gets 256 from vLLM unless told."""
    named = {path.stem: json.loads(path.read_text()).get("parallel_replies") for path in RECIPES}
    assert named == {"small_1x24gb": None, "small_1x24gb_a5000_4090": None, "llama70b_4xh100": None,
                     "llama70b_2xh200": None, "llama70b_2xh200_wide_search": None,
                     "llama70b_4xa100": 1024, "qwen7b_1xl40s": None,
                     "qwen32b_1x96gb": 256, "llama8b_1xa100": None}
    for path in RECIPES:
        source = json.loads(path.read_text())
        if source.get("parallel_replies"):
            assert source["box"]["min_gpu_mib"] >= 79000
            assert box_recipe(source, "b", 7200, int(5e9))["parallel_replies"] == source["parallel_replies"]


def test_the_runner_ends_after_two_failures_or_past_its_deadline(tmp_path: Path) -> None:
    folder = _runner_folder(tmp_path / "broken", time.time() + 600)
    orders = folder / "out/main/family_grid/work_orders"
    _write(orders, "one__deepseek__scoped")
    (orders / "broken").touch()
    assert _run(folder) == 15
    assert (folder / "RUNNER_DONE").read_text() == "exit 15\n"
    late = _runner_folder(tmp_path / "late", time.time() - 1)
    _write(late / "out/main/family_grid/work_orders", "one__deepseek__scoped")
    assert _run(late) == 0
    assert not list(late.rglob("*.replies.jsonl"))


def _slot_with_a_box(root: Path, monkeypatch: pytest.MonkeyPatch, fetched: list[str] | None) -> Path:
    """Slot b under a scratch checkout, with live box 7 and the record of what it fetched, if any."""
    monkeypatch.setattr(gpu_box, "REPO", root)
    slot = root / slot_folder("b")
    (slot / "launch").mkdir(parents=True)
    (slot / "recipe.json").write_text(json.dumps({
        "box": {}, "label": "idt-test-b", "remote_root": "/r", "out_rel": str(slot),
        "registry_rel": str(slot / "boxes.json")}))
    (slot / "boxes.json").write_text(json.dumps({"boxes": [{"id": 7, "host": "h", "port": 1}]}))
    if fetched is not None:
        (slot / "launch/weights_7.json").write_text(json.dumps(
            {"box": 7, "weights": [{"repository": name, "revision": "abc"} for name in fetched]}))
    return slot


class _FakeBox:
    """Answers the orders whose weights it holds. Two failures of another order end it, as on box 68464947."""

    def __init__(self, slot: Path, orders: Path, holds: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
        self.slot, self.orders, self.holds = slot, orders, holds
        self.folder = slot / "pulled/vast_7"
        self.folder.mkdir(parents=True)
        self.pushed: list[str] = []
        self.closed = 0
        monkeypatch.setattr(gpu_box, "pull", self.pull)
        monkeypatch.setattr(gpu_box, "_push_orders", self.push)
        monkeypatch.setattr(gpu_box, "close", self.close)

    def push(self, launch, host, port, orders) -> None:
        self.pushed += [path.name for path in orders]
        for path in orders:
            shutil.copy(path, self.folder)

    def pull(self, args) -> None:
        for path in open_work_orders(self.folder):
            if set(repositories_of([path])) <= set(self.holds):
                answer_work_orders([path], FakeSampler())
            else:
                self.end()
        gpu_box.take_answers_back(self.folder, self.orders)

    def end(self) -> None:
        (self.slot / "boxes.json").write_text(json.dumps({"boxes": [{"id": 7, "destroyed": True}]}))

    def close(self, args) -> None:
        self.closed += 1

    def serve(self, *targets: str) -> None:
        gpu_box.serve(argparse.Namespace(slot="b", orders=self.orders, targets=list(targets), families=1,
                                         every_seconds=0.0, settings=None))


def _collect(folder: Path, target: str, adapter: str) -> None:
    for seat, model in ((ModelSeat.TARGET, ServedModel(Serving.VLLM_ADAPTER, "maker/base", adapter)),
                        (ModelSeat.REFERENCE, BASE)):
        write_work_order(folder, WorkOrder(f"{target}__haiku__scoped", AuditStage.COLLECT, seat, model,
                                           (a_request("q1", 5),)))


TWO = "two__haiku__scoped__collect__target.json"


@pytest.mark.parametrize("recipe, environment", [
    ("small_1x24gb", None), ("qwen32b_1x96gb", {"VLLM_USE_FLASHINFER_SAMPLER": "0"})])
def test_launch_records_the_weights_and_passes_the_engines_environment(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recipe: str, environment: dict | None) -> None:
    orders = tmp_path / "orders"
    _write(orders, "one__deepseek__scoped", ADAPTER)
    slot = _slot_with_a_box(tmp_path, monkeypatch, None)
    (slot / "boxes.json").unlink()  # the slot is free
    for name in ("adapter", "base"):
        (tmp_path / "stage" / name).mkdir(parents=True)
        (tmp_path / "stage" / name / "_provenance.json").write_text(json.dumps({"commit": f"rev-{name}"}))
    known: list[bool] = []
    passed: list[dict | None] = []

    class FakeLaunch:
        out, recipe, recipe_path = slot, {"remote_root": "/r"}, slot / "recipe.json"

        def run(self, provision) -> None:
            provision(self, 7, "h", "1", {})

        def ssh(self, *_, **__) -> None: ...
        rsync = ssh

        def start_runner(self, *given) -> None:
            passed.append(given[-1])

    monkeypatch.setattr(gpu_box, "STAGE", tmp_path / "stage")
    monkeypatch.setattr(gpu_box, "check_base_models", lambda recipe, orders: None)
    monkeypatch.setattr(gpu_box, "stage_repositories", lambda names: dict.fromkeys(names, 1))
    monkeypatch.setattr(gpu_box, "_launch_of", lambda recipe: FakeLaunch())
    monkeypatch.setattr(gpu_box.core, "git_export", lambda *_: {})
    monkeypatch.setattr(gpu_box, "_push_orders",
                        lambda *_: known.append((slot / "launch/weights_7.json").exists()))
    gpu_box.launch(argparse.Namespace(recipe=recipe, slot="b", orders=orders, targets=(),
                                      replies=0, cap_usd=1.0))
    assert known == [True] and passed == [environment]
    assert json.loads((slot / "launch/weights_7.json").read_text()) == {"box": 7, "weights": [
        {"repository": "maker/adapter", "revision": "rev-adapter"},
        {"repository": "maker/base", "revision": "rev-base"}]}


def test_push_refuses_an_order_whose_adapter_the_box_did_not_fetch(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    orders = tmp_path / "orders"
    _collect(orders, "two", "maker/two")
    slot = _slot_with_a_box(tmp_path, monkeypatch, ["maker/base", "maker/one"])
    box = _FakeBox(slot, orders, [], monkeypatch)
    with pytest.raises(SystemExit) as ended:
        gpu_box.push(argparse.Namespace(slot="b", orders=orders, targets=()))
    assert ended.value.code == 1
    assert box.pushed == ["two__haiku__scoped__collect__reference.json"]
    assert capsys.readouterr().out.splitlines()[-1] == (
        f"NOT PUSHED {TWO}: box 7 did not fetch maker/two. Launch a box whose --targets include two.")


def test_push_refuses_every_order_when_the_record_of_the_weights_is_missing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    orders = tmp_path / "orders"
    _collect(orders, "two", "maker/two")
    box = _FakeBox(_slot_with_a_box(tmp_path, monkeypatch, None), orders, [], monkeypatch)
    with pytest.raises(SystemExit) as ended:
        gpu_box.push(argparse.Namespace(slot="b", orders=orders, targets=()))
    assert ended.value.code == 1 and box.pushed == []
    assert capsys.readouterr().out.splitlines()[-1] == (
        f"NOT PUSHED {TWO}: the record of the weights box 7 fetched is missing, and it needs maker/base, "
        "maker/two. Launch a box whose --targets include two.")


def test_serve_refuses_an_order_without_its_weights_and_takes_the_other_answers_back(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    """Box 68464947 held the adapter of one target and was sent the orders of two."""
    orders, holds = tmp_path / "orders", ["maker/base", "maker/one"]
    _collect(orders, "one", "maker/one")
    _collect(orders, "two", "maker/two")
    box = _FakeBox(_slot_with_a_box(tmp_path, monkeypatch, holds), orders, holds, monkeypatch)
    with pytest.raises(SystemExit) as ended:
        box.serve("one", "two")
    assert ended.value.code == 1 and box.closed == 1
    assert TWO not in box.pushed and len(box.pushed) == 3
    assert [path.name for path in open_work_orders(orders)] == [TWO]
    assert capsys.readouterr().out.splitlines()[-2:] == [
        f"NOT PUSHED {TWO}: box 7 did not fetch maker/two. Launch a box whose --targets include two.",
        f"1 of 4 collection orders unanswered: {TWO}"]


def test_serve_without_a_record_waits_only_for_the_orders_already_on_the_box(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    orders, holds = tmp_path / "orders", ["maker/base", "maker/one", "maker/two"]
    _collect(orders, "one", "maker/one")
    box = _FakeBox(_slot_with_a_box(tmp_path, monkeypatch, None), orders, holds, monkeypatch)
    for path in open_work_orders(orders):
        shutil.copy(path, box.folder)
    _collect(orders, "two", "maker/two")
    with pytest.raises(SystemExit) as ended:
        box.serve("one", "two")
    assert ended.value.code == 1 and box.closed == 1
    assert not [name for name in box.pushed if name.startswith("two")]
    assert len(open_work_orders(orders)) == 2
    lines = capsys.readouterr().out.splitlines()
    assert "the record of the weights box 7 fetched is missing" in lines[-2]
    assert lines[-1] == ("2 of 4 collection orders unanswered: "
                         f"two__haiku__scoped__collect__reference.json, {TWO}")


def test_serve_ends_with_an_error_when_the_box_is_gone_before_every_answer(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    orders, claimed = tmp_path / "orders", ["maker/base", "maker/two"]
    _collect(orders, "two", "maker/two")
    _write(orders, "three__haiku__scoped")
    # The box ends on an order that its record says it can answer.
    box = _FakeBox(_slot_with_a_box(tmp_path, monkeypatch, claimed), orders, ["maker/base"], monkeypatch)
    with pytest.raises(SystemExit) as ended:
        box.serve("two", "three")
    assert ended.value.code == 1 and box.closed == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        f"3 of 4 collection orders unanswered: {TWO}, three__collect (not written yet), "
        "three__collect (not written yet)")


def test_serve_carries_orders_and_answers_until_every_collection_is_back(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    here, box = tmp_path / "here", tmp_path / "box"
    box.mkdir()
    closed = []

    def write(stage: AuditStage) -> None:
        for seat in ModelSeat:
            write_work_order(here, WorkOrder("one__deepseek__scoped", stage, seat, BASE,
                                             (a_request("q1", 5),)))

    def pull(args) -> None:
        answer_work_orders(open_work_orders(box), FakeSampler())
        gpu_box.take_answers_back(box, here)
        if not (here / "one__deepseek__scoped__collect__target.json").exists() and any(box.iterdir()):
            write(AuditStage.COLLECT)

    def push(launch, host, port, orders) -> None:
        for path in orders:
            shutil.copy(path, box)

    write(AuditStage.ELICIT)
    _slot_with_a_box(tmp_path, monkeypatch, ["maker/base"])
    monkeypatch.setattr(gpu_box, "pull", pull)
    monkeypatch.setattr(gpu_box, "_push_orders", push)
    monkeypatch.setattr(gpu_box, "close", lambda args: closed.append(args.slot))
    gpu_box.serve(argparse.Namespace(slot="b", orders=here, targets=["one"], families=1,
                                     every_seconds=0.0, settings=None))
    assert closed == ["b"]
    assert len(list(here.glob("*.replies.jsonl"))) == 4


#: The card rows of `nvidia-smi topo -m` on box 68331091: four H100 NVL linked in two pairs.
PAIRED = ("GPU0 X NV12 NODE NODE 0-31,64-95 0 N/A;GPU1 NV12 X NODE NODE 0-31,64-95 0 N/A;"
          "GPU2 NODE NODE X NV12 0-31,64-95 0 N/A;GPU3 NODE NODE NV12 X 0-31,64-95 0 N/A;")
MESHED = ("GPU0 X NV4 NV4 NV4 PIX 0-63 0 N/A;GPU1 NV4 X NV4 NV4 PIX 0-63 0 N/A;"
          "GPU2 NV4 NV4 X NV4 NODE 0-63 0 N/A;GPU3 NV4 NV4 NV4 X NODE 0-63 0 N/A;")


def test_a_host_whose_cards_are_linked_in_pairs_is_refused() -> None:
    sys.path.insert(0, str(REPO))
    from script.analysis.petri_20261115.box_launch_core import card_is, unlinked_cards

    # Box 68338293 was destroyed at arrival because the offer's name has a space and the card's a hyphen.
    assert card_is("A100 SXM4", "NVIDIA A100-SXM4-80GB") and card_is("H100 NVL", "NVIDIA H100 NVL")
    assert card_is("RTX PRO 6000 S", "NVIDIA RTX PRO 6000 Blackwell Server Edition")
    assert not card_is("RTX PRO 6000 S", "NVIDIA RTX PRO 6000 Blackwell Workstation Edition")
    assert card_is("RTX 3090", "NVIDIA GeForce RTX 3090") and not card_is("A100 SXM4", "NVIDIA A100-PCIE-80GB")
    assert unlinked_cards(MESHED, 4) == []
    assert unlinked_cards(PAIRED, 4) == [
        "GPU0-GPU2:NODE", "GPU0-GPU3:NODE", "GPU1-GPU2:NODE", "GPU1-GPU3:NODE",
        "GPU2-GPU0:NODE", "GPU2-GPU1:NODE", "GPU3-GPU0:NODE", "GPU3-GPU1:NODE"]
    assert unlinked_cards("", 4) == ["0 card rows for 4 cards"]
    assert unlinked_cards("GPU0 X NV6 0-31 0 N/A;GPU1 NV6 X 0-31 0 N/A;", 2) == []
    assert unlinked_cards("GPU0 X SYS 0-31 0 N/A;GPU1 SYS X 32-63 1 N/A;", 2) == ["GPU0-GPU1:SYS", "GPU1-GPU0:SYS"]


@pytest.mark.parametrize("path", [p for p in RECIPES if "70b" in p.stem], ids=lambda path: path.stem)
def test_every_70b_recipe_asks_for_fully_linked_cards(path: Path) -> None:
    box = json.loads(path.read_text())["box"]
    assert box["all_cards_linked"] is True
    if box["num_gpus"] == 2:
        # One pair needs one link: the offer must report it, and the arrival check reads it.
        assert "bw_nvlink>=" in box["query"]
        return
    assert all(name.endswith(("SXM", "SXM4")) for name in box["gpu_names"])
    assert "NVL" not in box["query"] and "PCIE" not in box["query"]


def _no_box(*_, **__):
    raise AssertionError("the step went on to the box")


def _files(folder: Path) -> dict[str, bytes]:
    return {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def test_launch_refuses_a_slot_with_a_live_box_and_writes_nothing(tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    slot = _slot_with_a_box(tmp_path, monkeypatch, [])
    before = _files(slot)
    monkeypatch.setattr(gpu_box, "stage_repositories", _no_box)
    with pytest.raises(gpu_box.SlotInUse, match="live box 7"):
        gpu_box.launch(argparse.Namespace(recipe=RECIPES[0].stem, slot="b", orders=tmp_path,
                                          targets=(), replies=0, cap_usd=1.0))
    assert _files(slot) == before


def test_a_price_check_leaves_the_files_of_the_slot_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                          capsys: pytest.CaptureFixture) -> None:
    slot = _slot_with_a_box(tmp_path, monkeypatch, [])
    before = _files(slot)
    monkeypatch.setattr(gpu_box, "OFFERS", tmp_path / "offers")
    monkeypatch.setattr(gpu_box.core.Launch, "pick_offer", lambda self: ({"id": 1}, {"cost_usd": 0.5}))
    gpu_box.offers(argparse.Namespace(recipe=RECIPES[0].stem, slot="b", replies=800, model_gb=3.0, cap_usd=1.0))
    assert _files(slot) == before and '"cost_usd": 0.5' in capsys.readouterr().out


def test_launch_refuses_an_unmeasured_model_before_anything_is_staged(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path, "one__deepseek__scoped", ADAPTER)
    monkeypatch.setattr(gpu_box, "stage_repositories", _no_box)
    with pytest.raises(UnmeasuredBaseModel):
        gpu_box.launch(argparse.Namespace(recipe=RECIPES[0].stem, slot="a", orders=tmp_path,
                                          targets=(), replies=0, cap_usd=1.0))


def test_serve_refuses_fewer_families_than_ordered(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    for family in ("deepseek", "hy4"):
        _write(tmp_path, f"one__{family}__scoped")
    monkeypatch.setattr(gpu_box, "_live_box", _no_box)
    with pytest.raises(FamiliesLeftOut):
        gpu_box.serve(argparse.Namespace(slot="b", orders=tmp_path, targets=["one"], families=1,
                                         every_seconds=0.0, settings=None))


def test_a_family_that_orders_late_is_waited_for(tmp_path: Path) -> None:
    for family in ("deepseek", "hy4"):
        _write(tmp_path, f"one__{family}__scoped")
    assert collections_awaited(tmp_path, ["one"], 2) == 4
    _write(tmp_path, "one__haiku__scoped")
    assert collections_awaited(tmp_path, ["one"], 2) == 6
