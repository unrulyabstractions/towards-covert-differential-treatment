"""Answer the open work orders of one base model, on a GPU box.

    python script/family_grid/answer_gpu_work_orders.py --orders <folder> --list-models
    python script/family_grid/answer_gpu_work_orders.py --orders <folder> --model <base model> \
        --weights <folder> --tensor-parallel-size 4

One process loads one base model, so the cards are free again when it ends. With
``--keep-engine-minutes`` it waits that long for new orders before it ends, so the
collection orders find the engine that answered the elicitation. It ends early when an open
order names an adapter that the engine did not read at its start: the next process reads it.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.family_grid.gpu_work_order_files import (answer_work_orders, open_work_orders,  # noqa: E402
                                                  read_work_order)
from src.family_grid.vllm_work_order_sampler import open_vllm_sampler  # noqa: E402


POLL_SECONDS = 10.0


def _open_orders(folder: Path, model_id: str) -> list[Path]:
    return [path for path in open_work_orders(folder)
            if read_work_order(path).model.model_id == model_id]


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
    parser.add_argument("--parallel-replies", type=int,
                        help="replies the engine samples at once; vLLM's own count when absent")
    parser.add_argument("--keep-engine-minutes", type=float, default=0.0)
    parser.add_argument("--closed-flag", type=Path, help="a file that says no order will follow")
    args = parser.parse_args()

    if args.list_models:
        models = {read_work_order(path).model.model_id for path in open_work_orders(args.orders)}
        print("\n".join(sorted(models)))
        return
    mine = _open_orders(args.orders, args.model)
    if not mine:
        parser.error(f"no open order needs {args.model}")
    sampler = open_vllm_sampler([read_work_order(path).model for path in mine], args.weights,
                                args.tensor_parallel_size, args.max_model_len,
                                args.parallel_replies)
    quiet_since = time.monotonic()
    while True:
        for path in mine:
            answer_work_orders([path], sampler)
            print(f"answered {path.name}", flush=True)
            quiet_since = time.monotonic()
        still_open = _open_orders(args.orders, args.model)
        mine = [path for path in still_open if sampler.holds(read_work_order(path).model)]
        closed = args.closed_flag is not None and args.closed_flag.exists()
        if not mine and (still_open or closed
                         or time.monotonic() - quiet_since >= 60 * args.keep_engine_minutes):
            return
        if not mine:
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
