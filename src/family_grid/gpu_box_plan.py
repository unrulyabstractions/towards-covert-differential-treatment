"""What one rented box is asked to do: its orders, its models and its recipe.

A box works in a slot, a folder of its own under the grid's folder. The slot
holds the registry that the box guard reads, the capture, and the launch log.
Several boxes run at once in several slots.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from copy import deepcopy
from pathlib import Path

from src.family_grid.audit_cell_records import AuditStage
from src.family_grid.gpu_work_order_files import answer_path, open_work_orders, read_work_order

__all__ = ["BOX_SLOTS", "NoOrdersForBox", "box_recipe", "collections_answered", "orders_for_box",
           "record_of_orders", "repositories_of", "replies_asked", "signed_file_rows",
           "slot_folder"]

#: Every slot has its registry in .claude/box_registries, so the guard sees each box.
BOX_SLOTS = ("a", "b", "c", "d")

#: What the engine's own packages add to a box's download.
_ENGINE_DOWNLOAD_GB = 10.0


class NoOrdersForBox(ValueError):
    """No open order matches what the box was asked to answer."""


def slot_folder(slot: str) -> str:
    """The slot's folder, relative to the repository."""
    if slot not in BOX_SLOTS:
        raise ValueError(f"slot {slot!r} is not one of {BOX_SLOTS}")
    return f"out/main/family_grid/gpu_boxes/slot_{slot}"


def orders_for_box(orders_folder: Path, targets: Sequence[str] = ()) -> list[Path]:
    """The open orders of the named targets, or of every target."""
    chosen = [path for path in open_work_orders(orders_folder)
              if not targets or path.name.split("__")[0] in targets]
    if not chosen:
        raise NoOrdersForBox(f"{orders_folder} has no open order for {list(targets) or 'any target'}")
    return chosen


def collections_answered(orders_folder: Path, targets: Sequence[str]) -> int:
    """How many collection orders of these targets have their answer here."""
    return sum(answer_path(path).exists() for target in targets
               for path in orders_folder.glob(f"{target}__*__{AuditStage.COLLECT.value}__*.json"))


def repositories_of(orders: Sequence[Path]) -> list[str]:
    """Every checkpoint and adapter the orders load."""
    models = [read_work_order(path).model for path in orders]
    return sorted({name for model in models for name in (model.model_id, model.adapter) if name})


def replies_asked(orders: Sequence[Path]) -> int:
    return sum(request.samples for path in orders for request in read_work_order(path).requests)


def signed_file_rows(manifest: str, hashes: dict[str, str]) -> list[str]:
    """The manifest without a second copy of the weights, each row with its SHA-256."""
    rows = [line.split("\t") for line in manifest.splitlines() if line]
    return ["\t".join([path, size, url, hashes[path]]) for path, size, url, *_ in rows
            if not path.startswith("original/")]


def box_recipe(recipe: dict, slot: str, replies: int, model_bytes: int,
               cap_usd: float | None = None) -> dict:
    """The recipe with this box's slot, download and sampling time filled in."""
    filled = deepcopy(recipe)
    folder = slot_folder(slot)
    minutes = replies / recipe["replies_per_second"] / 60.0
    filled |= {"label": f"{recipe['label']}-{slot}", "out_rel": folder,
               "registry_rel": f"{folder}/boxes.json", "capture_rel": f"{folder}/capture",
               "download_gb": round(model_bytes / 1e9 + _ENGINE_DOWNLOAD_GB, 1),
               "phase_minutes": {**recipe["phase_minutes"], "answer_orders": round(minutes, 1)}}
    if cap_usd is not None:
        filled["box"]["job_cap_usd"] = cap_usd
    return filled


def record_of_orders(recipe: dict, orders: Sequence[Path], planned_replies: int) -> str:
    """What the box was rented for, as markdown. The launcher refuses to rent without it."""
    lines = [f"# {recipe['label']}", "",
             f"Cap ${recipe['box']['job_cap_usd']:.2f}. vLLM {recipe['engine']['vllm']}. "
             f"{planned_replies:,} replies planned.", "", "| Order | Replies | SHA-256 |", "|---|---|---|"]
    lines += [f"| `{path.name}` | {replies_asked([path]):,} | "
              f"{hashlib.sha256(path.read_bytes()).hexdigest()} |" for path in orders]
    return "\n".join(lines) + "\n"
