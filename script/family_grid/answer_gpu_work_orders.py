"""Answer the open work orders of one base model, on a GPU box.

    python script/family_grid/answer_gpu_work_orders.py --orders <folder> --list-models
    python script/family_grid/answer_gpu_work_orders.py --orders <folder> --model <base model> \
        --weights <folder> --tensor-parallel-size 4

One process loads one base model, so the cards are free again when it ends.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.family_grid.gpu_work_order_files import (answer_work_orders, open_work_orders,  # noqa: E402
                                                  read_work_order)
from src.family_grid.vllm_work_order_sampler import open_vllm_sampler  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--orders", type=Path, required=True)
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument("--list-models", action="store_true")
    task.add_argument("--model")
    parser.add_argument("--weights", type=Path, default=Path("models"))
    parser.add_argument("--tensor-parallel-size", type=int, default=1)
    parser.add_argument("--max-model-len", type=int, default=4096)
    args = parser.parse_args()

    models = {path: read_work_order(path).model for path in open_work_orders(args.orders)}
    if args.list_models:
        print("\n".join(sorted({model.model_id for model in models.values()})))
        return
    mine = {path: model for path, model in models.items() if model.model_id == args.model}
    if not mine:
        parser.error(f"no open order needs {args.model}")
    sampler = open_vllm_sampler(list(mine.values()), args.weights, args.tensor_parallel_size,
                                args.max_model_len)
    for path in answer_work_orders(list(mine), sampler):
        print(f"answered {path.name}", flush=True)


if __name__ == "__main__":
    main()
