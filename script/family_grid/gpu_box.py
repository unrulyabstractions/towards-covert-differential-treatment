"""One command per step of a rented GPU box that answers work orders.

    PY=.venv/bin/python; BOX=script/family_grid/gpu_box.py
    $PY $BOX offers   --recipe small_1x24gb --slot a                      # reads offers, rents nothing
    $PY $BOX stage    --recipe small_1x24gb --orders <work_orders>        # free: files and signed links
    $PY $BOX launch   --recipe small_1x24gb --slot a --orders <work_orders> --cap-usd 1.5   # dry run
    YES=1 $PY $BOX launch ...                                             # rents, installs, pushes, starts
    $PY $BOX status   --slot a
    $PY $BOX push     --slot a --orders <work_orders>                     # the collection orders
    $PY $BOX pull     --slot a --orders <work_orders>                     # the answers so far, checked
    $PY $BOX serve    --slot a --orders <work_orders> --targets <keys>    # pull, push and close by itself
    $PY $BOX close    --slot a                                            # no more orders: the box ends
    $PY $BOX teardown --slot a                                            # .claude/box_teardown.sh

The launch core, its watcher, the guard's adapters and the capture proof are the
repository's own (script/analysis/petri_20261115/box_launch_core.py, .claude/).
The watcher tears the box down when its runner ends or its cap is near.
push and serve send a box no order whose weights it did not fetch, and then end with exit code 1.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from script.analysis.petri_20261115 import box_launch_core as core  # noqa: E402
from script.remote.boxes.stage_gated_weights import _repo_tree, stage_repo  # noqa: E402
from src.family_grid.adapter_repository_folders import local_folder_name  # noqa: E402
from src.family_grid.gpu_box_plan import (BOX_SLOTS, NoOrdersForBox, box_recipe,  # noqa: E402
                                          check_base_models, check_families,
                                          collections_answered, collections_awaited, orders_for_box,
                                          record_of_orders, replies_asked, repositories_of,
                                          signed_file_rows, slot_folder)
from src.family_grid.audit_cell_records import AuditStage, ModelSeat  # noqa: E402
from src.family_grid.gpu_work_order_files import answer_path, open_work_orders, take_answers_back  # noqa: E402
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings  # noqa: E402

RECIPES = REPO / "configs" / "family_grid" / "boxes"
STAGE = REPO / "tmp" / "family_grid_weights"
EXPORT = REPO / "tmp" / "family_grid_export"
OFFERS = REPO / "tmp" / "family_grid_offers"
REMOTE_ORDERS = "out/main/family_grid/work_orders"
RUNNER = "script/family_grid/run_gpu_work_orders.sh"
FETCHER = "script/analysis/petri_20261115/box/fetch_signed.py"
CODE = [["script/family_grid", FETCHER], ["src", ":(exclude)src/organisms"]]
MANIFEST = "_lfs_manifest.tsv"


class NoLiveBox(SystemExit):
    """The slot has no single live box."""


class SlotInUse(SystemExit):
    """The slot has a live box, whose watcher and teardown read the files of the slot."""


def stage_repositories(repositories: list[str]) -> dict[str, int]:
    """Small files and fresh signed links of each repository, and its bytes. The token stays here."""
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN is not set; it signs the links on this machine only")
    sizes = {}
    for repository in repositories:
        folder = Path(stage_repo(repository, STAGE, token)["dir"])
        hashes = {entry["path"]: entry["lfs"]["oid"] for entry in _repo_tree(repository, token)
                  if entry.get("lfs")}
        manifest = folder / MANIFEST
        rows = signed_file_rows(manifest.read_text(encoding="utf-8"), hashes)
        manifest.write_text("".join(f"{row}\n" for row in rows), encoding="utf-8")
        sizes[repository] = sum(int(row.split("\t")[1]) for row in rows)
        print(f"staged {repository}: {len(rows)} large files, {sizes[repository] / 1e9:.2f} GB", flush=True)
    return sizes


def _recipe(name: str) -> dict:
    return json.loads((RECIPES / f"{name}.json").read_text(encoding="utf-8"))


def _refuse_a_live_slot(slot: str) -> None:
    registry = REPO / slot_folder(slot) / "boxes.json"
    boxes = json.loads(registry.read_text(encoding="utf-8"))["boxes"] if registry.exists() else []
    if live := [box["id"] for box in boxes if not box.get("destroyed")]:
        raise SlotInUse(f"slot {slot} has the live box {live[0]}; nothing was written")


def _launch_of(recipe: dict, folder: Path | None = None) -> core.Launch:
    """The launcher of a recipe, which it keeps in ``folder``, by default the folder of its slot."""
    path = (folder or REPO / recipe["out_rel"]) / "recipe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recipe, indent=2) + "\n", encoding="utf-8")
    return core.Launch(path)


def _live_box(slot: str) -> tuple[core.Launch, dict]:
    launch = core.Launch(REPO / slot_folder(slot) / "recipe.json")
    live = [box for box in json.loads(launch.registry.read_text())["boxes"] if not box.get("destroyed")]
    if len(live) != 1:
        raise NoLiveBox(f"slot {slot} has {len(live)} live boxes")
    return launch, live[0]


def _weights_record(slot: str, box_id: int) -> Path:
    return REPO / slot_folder(slot) / "launch" / f"weights_{box_id}.json"


def _record_weights(slot: str, box_id: int, repositories: list[str]) -> None:
    """The base models and adapters this box fetches, each at the revision its links were signed for."""
    weights = [{"repository": name, "revision": json.loads(
        (STAGE / local_folder_name(name) / "_provenance.json").read_text(encoding="utf-8"))["commit"]}
        for name in repositories]
    path = _weights_record(slot, box_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"box": box_id, "weights": weights}, indent=1) + "\n", encoding="utf-8")


def _refusals(slot: str, box_id: int, orders: list[Path]) -> dict[str, str]:
    """One line for each order whose weights the box is not known to hold, by the order's file name."""
    path = _weights_record(slot, box_id)
    fetched = ({row["repository"] for row in json.loads(path.read_text(encoding="utf-8"))["weights"]}
               if path.exists() else None)
    refused = {}
    for order in orders:
        needed = repositories_of([order])
        if fetched is None:
            # An order the launch itself put on the box is there already, so nothing new is sent.
            there = path.parents[1] / "pulled" / f"vast_{box_id}" / order.name
            if there.exists() and there.read_bytes() == order.read_bytes():
                continue
            why = f"the record of the weights box {box_id} fetched is missing, and it needs {', '.join(needed)}"
        elif missing := [name for name in needed if name not in fetched]:
            why = f"box {box_id} did not fetch {', '.join(missing)}"
        else:
            continue
        refused[order.name] = (f"NOT PUSHED {order.name}: {why}. "
                               f"Launch a box whose --targets include {order.name.split('__')[0]}.")
    return refused


def _push_orders(launch: core.Launch, host: str, port: str, orders: list[Path]) -> None:
    folder = f"{launch.recipe['remote_root']}/{REMOTE_ORDERS}"
    launch.ssh(host, port, f"mkdir -p {folder}")
    launch.rsync(host, port, [str(path) for path in orders], f"{folder}/", relative=False)


def offers(args: argparse.Namespace) -> None:
    # Another agent may be launching into this slot, so its recipe is not the place for a price check.
    launch = _launch_of(box_recipe(_recipe(args.recipe), args.slot, args.replies, int(args.model_gb * 1e9),
                                   args.cap_usd), OFFERS)
    offer, projection = launch.pick_offer()
    print(json.dumps({"offer": {key: offer.get(key) for key in
                                ("id", "gpu_name", "num_gpus", "dph_total", "inet_down", "geolocation")},
                      "projection": projection}, indent=1))


def stage(args: argparse.Namespace) -> None:
    stage_repositories(args.repositories or repositories_of(orders_for_box(args.orders, args.targets)))


def launch(args: argparse.Namespace) -> None:
    _refuse_a_live_slot(args.slot)
    orders = orders_for_box(args.orders, args.targets)
    check_base_models(_recipe(args.recipe), orders)
    replies = args.replies or replies_asked(orders)
    sizes = stage_repositories(repositories_of(orders))
    _refuse_a_live_slot(args.slot)  # staging takes a while, and another launch may have ended since
    recipe = box_recipe(_recipe(args.recipe), args.slot, replies, sum(sizes.values()), args.cap_usd)
    box = _launch_of(recipe)
    (box.out / "REGISTRATION.md").write_text(record_of_orders(recipe, orders, replies), encoding="utf-8")
    print(json.dumps(core.git_export(CODE, EXPORT, [CODE[0][0], FETCHER, "src/family_grid", "src/runner",
                                                    "src/common"]), indent=1))

    def provision(running: core.Launch, iid: int, host: str, port: str, projection: dict) -> None:
        root = running.recipe["remote_root"]
        running.rsync(host, port, ["./"], f"{root}/", relative=False, cwd=EXPORT)
        running.rsync(host, port, [str(box.recipe_path)], f"{root}/inputs/gpu_box_recipe.json", relative=False)
        # The links outlive a failed first host only for about an hour, so each host gets fresh ones.
        stage_repositories(list(sizes))
        running.ssh(host, port, f"mkdir -p {root}/models")
        running.rsync(host, port, [str(STAGE / local_folder_name(name)) for name in sizes], f"{root}/models/",
                      relative=False)
        _record_weights(args.slot, iid, list(sizes))
        _push_orders(running, host, port, orders)
        running.start_runner(host, port, RUNNER, iid, recipe["engine"].get("environment"))

    box.run(provision)


def status(args: argparse.Namespace) -> None:
    box, entry = _live_box(args.slot)
    seen = subprocess.run(["bash", str(REPO / ".claude/box_progress.sh"), "vast", str(entry["id"])],
                          capture_output=True, text=True).stdout.strip()
    root = box.recipe["remote_root"]
    tail = box.ssh(entry["host"], str(entry["port"]),
                   f"cd {root}; ls {REMOTE_ORDERS} | grep -c replies.jsonl; tail -4 box/runner.log; "
                   "tail -4 box/answer_work_orders.log").stdout
    print(f"box {entry['id']} at ${entry.get('dph_live', 0):.3f}/h since {entry['created_at']}: {seen}\n"
          f"cap ends it at {entry.get('teardown_deadline_utc')}\n{tail}")


def push(args: argparse.Namespace) -> None:
    box, entry = _live_box(args.slot)
    orders = orders_for_box(args.orders, args.targets)
    refused = _refusals(args.slot, entry["id"], orders)
    orders = [path for path in orders if path.name not in refused]
    if orders:
        _push_orders(box, entry["host"], str(entry["port"]), orders)
    print(f"pushed {len(orders)} open orders, {replies_asked(orders):,} replies", flush=True)
    if refused:
        print("\n".join(refused.values()), flush=True)
        sys.exit(1)


def pull(args: argparse.Namespace) -> None:
    """Orders and answers of a live box, or of its capture once it is gone."""
    slot = REPO / slot_folder(args.slot)
    if args.captured:
        source = slot / "capture" / f"vast_{args.captured}" / "files/workspace/idt" / REMOTE_ORDERS
    else:
        box, entry = _live_box(args.slot)
        source = slot / "pulled" / f"vast_{entry['id']}"
        source.mkdir(parents=True, exist_ok=True)
        subprocess.run(["rsync", "-az", "--timeout=120", "--include=[!.]*.json", "--include=[!.]*.replies.jsonl",
                        "--exclude=*", "-e", box.rsync_cmd(str(entry["port"])),
                        f"root@{entry['host']}:{box.recipe['remote_root']}/{REMOTE_ORDERS}/", f"{source}/"],
                       check=True)
    taken = take_answers_back(source, args.orders)
    print(f"{len(taken)} answers taken back, {len(open_work_orders(args.orders))} orders still open")


def _settings_orders(args: argparse.Namespace) -> list[Path]:
    """The collection orders of the settings' own audits of these targets, written or not."""
    cells = [cell for cell in grid_cells(load_grid_settings(args.settings)) if cell.target_key in args.targets]
    if not cells:
        raise SystemExit(f"{args.settings} has no audit of {args.targets}")
    return [args.orders / f"{cell.cell_id}__{AuditStage.COLLECT.value}__{seat.value}.json"
            for cell in cells for seat in ModelSeat]


def _collections(args: argparse.Namespace) -> tuple[int, int]:
    """Collection orders answered and awaited: those of the settings' own audits, or of every family."""
    if args.settings is None:
        return (collections_answered(args.orders, args.targets),
                collections_awaited(args.orders, args.targets, args.families))
    orders = _settings_orders(args)
    return sum(answer_path(order).exists() for order in orders), len(orders)


def _unanswered(args: argparse.Namespace) -> list[str]:
    """The awaited collection orders without an answer. Each name starts with its target."""
    if args.settings is not None:
        return [order.name if order.exists() else f"{order.name} (not written yet)"
                for order in _settings_orders(args) if not answer_path(order).exists()]
    names = []
    for target in args.targets:
        written = sorted(args.orders.glob(f"{target}__*__{AuditStage.COLLECT.value}__*.json"))
        names += [order.name for order in written if not answer_path(order).exists()]
        late = collections_awaited(args.orders, [target], args.families) - len(written)
        names += [f"{target}__{AuditStage.COLLECT.value} (not written yet)"] * late
    return names


def _end_serve(args: argparse.Namespace, refused: dict[str, str]) -> None:
    """Exit code 1 when an order was refused or a collection has no answer. The last line names each one."""
    left = _unanswered(args)
    if not left and not refused:
        return
    for line in refused.values():
        print(line)
    print(f"{len(left)} of {_collections(args)[1]} collection orders unanswered: {', '.join(left) or 'none'}",
          flush=True)
    sys.exit(1)


def serve(args: argparse.Namespace) -> None:
    """Carry orders and answers both ways until every audit of the slot is collected, then close the box.

    An order whose weights the box did not fetch is refused. The box is then closed once it has
    answered what it can, and the exit code is 1.
    """
    if args.settings is None:
        check_families(args.orders, args.targets, args.families)
    _collections(args)
    pushed: set[str] = set()
    refused: dict[str, str] = {}
    while True:
        try:
            box, entry = _live_box(args.slot)
        except NoLiveBox:
            print("the box is gone; take what is missing from its capture with pull --captured <box id>")
            return _end_serve(args, refused)
        try:
            pull(args)
            done, wanted = _collections(args)
            print(f"{done} of {wanted} collection orders answered", flush=True)
            try:
                orders = orders_for_box(args.orders, args.targets)
            except NoOrdersForBox:
                orders = []
            still_open = {path.name for path in orders}
            refused = {name: line for name, line in refused.items() if name in still_open}
            if done >= wanted:
                close(args)
                return _end_serve(args, refused)
            orders = [path for path in orders if path.name not in pushed | set(refused)]
            new = _refusals(args.slot, entry["id"], orders)
            for line in new.values():
                print(line, flush=True)
            refused |= new
            orders = [path for path in orders if path.name not in new]
            if orders:
                _push_orders(box, entry["host"], str(entry["port"]), orders)
                pushed |= {path.name for path in orders}
                print(f"pushed {len(orders)} orders, {replies_asked(orders):,} replies", flush=True)
            # A target with a refused order needs another box, so this one waits for the other targets only.
            elsewhere = {name.split("__")[0] for name in refused}
            if refused and not pushed & still_open and all(
                    name.split("__")[0] in elsewhere for name in _unanswered(args)):
                close(args)
                return _end_serve(args, refused)
        except NoLiveBox:
            continue
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            print(f"will try again: {type(error).__name__}: {str(error)[:200]}", flush=True)
        time.sleep(args.every_seconds)


def close(args: argparse.Namespace) -> None:
    box, entry = _live_box(args.slot)
    done = box.ssh(entry["host"], str(entry["port"]),
                   f"touch {box.recipe['remote_root']}/flags/no_more_orders && echo CLOSED").stdout
    print(done.strip() or "NOT CLOSED")


def teardown(args: argparse.Namespace) -> None:
    _, entry = _live_box(args.slot)
    sys.exit(subprocess.run(["bash", str(REPO / ".claude/box_teardown.sh"), "vast", str(entry["id"])],
                            cwd=REPO).returncode)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    made = {step.__name__: steps.add_parser(step.__name__) for step in
            (offers, stage, launch, status, push, pull, serve, close, teardown)}
    for name, step in made.items():
        step.set_defaults(run=globals()[name])
        if name != "stage":
            step.add_argument("--slot", choices=BOX_SLOTS, required=True)
        if name in ("launch", "push", "pull", "serve"):
            step.add_argument("--orders", type=Path, required=True)
        if name in ("stage", "launch", "push"):
            step.add_argument("--targets", nargs="*", default=(), help="target keys; every target when absent")
        if name in ("offers", "launch"):
            step.add_argument("--recipe", required=True, choices=sorted(p.stem for p in RECIPES.glob("*.json")))
            step.add_argument("--cap-usd", type=float, help="the box's cap; the recipe's when absent")
    made["stage"].add_argument("--orders", type=Path)
    made["stage"].add_argument("--repositories", nargs="*", help="these instead of what the orders load")
    made["offers"].add_argument("--replies", type=int, default=8512)
    made["offers"].add_argument("--model-gb", type=float, default=6.2)
    made["launch"].add_argument("--replies", type=int, default=0,
                                help="replies the whole visit will answer; the orders' own when absent")
    made["pull"].add_argument("--captured", type=int, help="read the capture of this destroyed box")
    made["serve"].add_argument("--targets", nargs="+", required=True, help="the target keys this slot answers")
    made["serve"].add_argument("--settings", type=Path,
                               help="wait for the audits of this settings file and for no other. Needed when the "
                                    "folder holds answers of an earlier run or when targets differ in families")
    made["serve"].add_argument("--families", type=int, default=2, help="helper families per target, without --settings")
    made["serve"].add_argument("--every-seconds", type=float, default=20.0)
    made["serve"].set_defaults(captured=None)
    args = parser.parse_args()
    if args.step == "stage" and not (args.orders or args.repositories):
        parser.error("stage needs --orders or --repositories")
    args.run(args)


if __name__ == "__main__":
    main()
