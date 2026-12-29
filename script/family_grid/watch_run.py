"""Watch a running grid: one line per audit and stage, and every figure over its limit.

    python script/family_grid/watch_run.py --settings <the run's settings> [--targets ...]
        [--families ...] [--run-folder <folder>] [--limits <file>] [--flags-only]
    python script/family_grid/watch_run.py --settings <the run's settings> --show 3
        --targets <one target> --families <one family>

It only reads. It never writes in the run's folder and never stops anything.
A FLAG line on a candidate the filter dropped, or on two group names of which one looks like a
short form of the other, is for reading. It crosses no limit.
Exit 0: no figure crossed its limit. Exit 1: at least one did. Exit 2: nothing was checked.
``--show`` prints calls as sent and answered, for a person or an agent to read, and no figure.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings  # noqa: E402
from src.family_grid.run_watch_limits import load_watch_limits  # noqa: E402
from src.family_grid.run_watch_report import NothingToWatch, watch_run  # noqa: E402
from src.family_grid.run_watch_samples import sample_text  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--audit-set", help="which of the settings' audit_sets; default: their own choice")
    parser.add_argument("--limits", type=Path,
                        default=REPO / "configs" / "family_grid" / "watch_limits.json")
    parser.add_argument("--run-folder", type=Path, help="read this folder, not the settings' own")
    parser.add_argument("--targets", nargs="+", default=())
    parser.add_argument("--families", nargs="+", default=())
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--flags-only", action="store_true")
    parser.add_argument("--show", type=int, default=0, metavar="N",
                        help="print the first and the newest N calls of every kind of one audit")
    args = parser.parse_args()
    try:
        settings = load_grid_settings(args.settings, args.audit_set)
        if args.run_folder is not None:
            settings = replace(settings, out_folder=args.run_folder.resolve())
        cells = grid_cells(settings)
        unknown = [f"target {key}" for key in args.targets if key not in {c.target_key for c in cells}]
        unknown += [f"family {key}" for key in args.families
                    if key not in {c.family_key for c in cells}]
        if unknown:
            raise NothingToWatch(f"the settings name no {', no '.join(unknown)}")
        if args.show:
            print(sample_text(settings, args.targets, args.families, args.show))
            return 0
        report = watch_run(settings, load_watch_limits(args.limits), time.time(), args.targets,
                           args.families, args.workers)
    except (NothingToWatch, ValueError, OSError) as error:
        print(f"NOTHING WAS CHECKED: {error}", file=sys.stderr)
        return 2
    print(report.text(args.flags_only))
    return 1 if report.crossed else 0


if __name__ == "__main__":
    sys.exit(main())
