"""Copy a box's captured answers beside the orders they answer, each one checked.

    python script/family_grid/return_gpu_answers.py --captured <the box's work_orders folder> \
        --orders out/main/family_grid/work_orders
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.family_grid.gpu_work_order_files import open_work_orders, take_answers_back  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--captured", type=Path, required=True)
    parser.add_argument("--orders", type=Path, required=True)
    args = parser.parse_args()
    taken = take_answers_back(args.captured, args.orders)
    print(f"{len(taken)} answers taken back, {len(open_work_orders(args.orders))} orders still open")


if __name__ == "__main__":
    main()
