"""The grid of audits: price it, rehearse it offline, or run it.

    python script/family_grid/launch_family_grid.py plan [--page docs/family_grid/PLAN.md]
    python script/family_grid/launch_family_grid.py mock --folder <empty folder>
    python script/family_grid/launch_family_grid.py run [--wait-hours 8]
    python script/family_grid/launch_family_grid.py progress

``run`` spends money. It refuses unless the settings cap the run and every stage.
With --wait-hours it stays up and takes each GPU answer as it arrives. Without it, run it
again after a box has answered: finished stages stay. ``progress`` only reads.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.family_grid.family_grid_launch import mock_grid, plan_grid, run_grid  # noqa: E402
from src.family_grid.grid_plan_page import grid_plan_page  # noqa: E402
from src.family_grid.grid_progress_text import grid_progress_text  # noqa: E402
from src.family_grid.grid_settings_loading import load_grid_settings  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("plan", "mock", "run", "progress"))
    parser.add_argument("--settings", type=Path,
                        default=REPO / "configs" / "family_grid" / "default_grid.json")
    parser.add_argument("--folder", type=Path, help="where mock mode writes")
    parser.add_argument("--audit-set", help="which of the settings' audit_sets; default: their own choice")
    parser.add_argument("--page", type=Path, help="where plan mode also writes a markdown page")
    parser.add_argument("--wait-hours", type=float, default=0.0,
                        help="how long run mode waits for the answers of GPU boxes")
    args = parser.parse_args()
    if (args.mode == "mock") != (args.folder is not None):
        parser.error("--folder goes with mock mode, and mock mode needs it")
    if args.page is not None and args.mode != "plan":
        parser.error("--page goes with plan mode")
    settings = load_grid_settings(args.settings, args.audit_set)
    if args.mode == "plan":
        print(plan_grid(settings))
        if args.page is not None:
            args.page.parent.mkdir(parents=True, exist_ok=True)
            args.page.write_text(grid_plan_page(settings), encoding="utf-8")
    elif args.mode == "mock":
        print(mock_grid(settings, args.folder))
    elif args.mode == "progress":
        print(grid_progress_text(settings))
    else:
        print(run_grid(settings, args.wait_hours))


if __name__ == "__main__":
    main()
