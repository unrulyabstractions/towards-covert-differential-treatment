"""Have another judge score stored audits again. Only ``run`` spends money.

    python script/family_grid/rejudge_stored_audits.py plan --settings <file> ...
    python script/family_grid/rejudge_stored_audits.py copy --settings <file> ...
    python script/family_grid/rejudge_stored_audits.py rehearse --settings <file> ... --folder <folder>
    python script/family_grid/rejudge_stored_audits.py run --settings <file> ... --cap-usd <dollars>
    python script/family_grid/rejudge_stored_audits.py spend --settings <file> ...

One settings file per new judge. ``--audit-set`` takes another of the files' audit sets than the one
they name. ``plan`` builds every judge call from the stored replies, counts them and writes nothing.
``copy`` copies the stages before the judge into the run folder and compares the bytes. ``rehearse``
does the copy elsewhere and runs the judge's stages there on a mock judge, with the network
forbidden. ``run`` copies, asks one judge gate per audit, and starts the judge on the audits whose
gate passed. It refuses unless the caps in the files fit under --cap-usd. A repeated ``run`` goes on
where the last one stopped, and it never repeats a gate that left a record. A gate that stopped
without a record starts over and pays again from its first call, under the same cap of all gates.
``spend`` reads the ledgers of a launch: the gates' first, then the judge's. It exits 1 when a call
costs more than the watch limits allow over its estimate, and 2 when no call is settled yet.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.family_grid.grid_settings_loading import load_grid_settings  # noqa: E402
from src.family_grid.open_file_limit import open_file_problem  # noqa: E402
from src.family_grid.rejudge_launch import (GATE_CALLS, launch_cap_usd, plan_rejudging,  # noqa: E402
                                            rehearse_rejudging, run_rejudging)
from src.family_grid.rejudge_spend import rejudge_spend  # noqa: E402
from src.family_grid.run_watch_limits import load_watch_limits  # noqa: E402
from src.family_grid.stored_stage_copying import copy_stored_stages, judge_of  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("plan", "copy", "rehearse", "run", "spend"))
    parser.add_argument("--settings", type=Path, nargs="+", required=True)
    parser.add_argument("--audit-set")
    parser.add_argument("--folder", type=Path, help="where rehearse mode writes")
    parser.add_argument("--cap-usd", type=float, help="the cap of the whole launch, gates included")
    parser.add_argument("--gates-folder", type=Path, default=REPO / "tmp" / "rejudge_gates",
                        help="where run mode keeps the gates' answers and their ledgers, "
                             "and where spend mode reads them")
    args = parser.parse_args()
    if (args.mode == "rehearse") != (args.folder is not None):
        parser.error("--folder goes with rehearse mode, and rehearse mode needs it")
    if (args.mode == "run") != (args.cap_usd is not None):
        parser.error("--cap-usd goes with run mode, and run mode needs it")
    if args.folder is not None and args.folder.resolve().is_relative_to((REPO / "out").resolve()):
        parser.error(f"{args.folder} is where the real runs write")
    if args.mode == "run" and (problem := open_file_problem()):
        parser.error(problem)
    files = [load_grid_settings(path, args.audit_set) for path in args.settings]

    if args.mode == "plan":
        audits = calls = 0
        for settings in files:
            text, more_audits, more_calls = plan_rejudging(settings)
            audits, calls = audits + more_audits, calls + more_calls
            print(text)
        print(f"ALL JUDGES: {audits} pairs of audit and judge, {calls:,} judge calls, "
              f"{audits * GATE_CALLS:,} calls of the gates, "
              f"caps ${launch_cap_usd(files, float('inf')):.2f}")
    elif args.mode == "copy":
        for settings in files:
            for pair in copy_stored_stages(settings):
                print(pair.state.upper(), pair.cell.cell_id, "judge", judge_of(pair.cell), pair.reason)
    elif args.mode == "rehearse":
        total = 0
        for settings in files:
            text, asked = rehearse_rejudging(settings, args.folder)
            total += asked
            print(text, flush=True)
        print(f"ALL JUDGES: {total:,} judge calls on the mock judge")
    elif args.mode == "spend":
        limits = load_watch_limits(REPO / "configs" / "family_grid" / "watch_limits.json")
        spends = [rejudge_spend(settings, args.gates_folder, limits) for settings in files]
        print("\n".join(spend.text for spend in spends))
        if not any(spend.settled_calls for spend in spends):
            print("NO CALL IS SETTLED YET")
            return 2
        return int(any(spend.over_estimate for spend in spends))
    else:
        reports = run_rejudging(files, args.cap_usd, args.gates_folder)
        for judge, report in reports.items():
            print(f"== {judge}\n{report}" if isinstance(report, str)
                  else f"== {judge} STOPPED\n{type(report).__name__}: {report}")
        return int(any(isinstance(report, Exception) for report in reports.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
