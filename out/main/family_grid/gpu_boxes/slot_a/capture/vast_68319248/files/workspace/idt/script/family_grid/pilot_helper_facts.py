"""Confirm the facts the helper registry marks 'unverified until the pilot'. Spends money.

    python script/family_grid/pilot_helper_facts.py --cap-usd 0.50 --folder <empty folder>

Each family gets an equal share of the cap, and every call goes through the spend
ledger. ``--with-batch`` also submits a small batch where a family has a batch API and
waits for it, which can take hours. The registry is not changed: read ``facts.json``,
then edit the registry by hand.
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import save_json  # noqa: E402
from src.family_grid.batch_judge_transport import open_batch_caller  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.helper_call_records import HelperFamily, SpendLedger  # noqa: E402
from src.family_grid.helper_family_registry import helper_families, helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.pilot_fact_checks import (AttemptRecorder, PilotReplies,  # noqa: E402
                                               batch_probes, burst_probes, cap_probes,
                                               check_family_facts, short_probes)
from src.family_grid.spend_ledger_file import open_spend_ledger  # noqa: E402


def probe_family(family: HelperFamily, ledger: SpendLedger, cap_usd: float, folder: Path,
                 with_batch: bool) -> dict:
    """Send one family's probes and check its facts. An error is reported beside them."""
    stage_id = f"pilot_helper_facts/{family.key}"
    ledger.open_stage(stage_id, cap_usd)
    recorder, batch, error = AttemptRecorder(open_helper_backend(family)), [], None
    caller = open_capped_caller(recorder, ledger, stage_id, folder / f"{family.key}.jsonl")
    try:
        caller.ask_all([*short_probes(), *cap_probes()])
        caller.ask_all(burst_probes(family))
        if with_batch and family.batch_price is not None:
            batch = open_batch_caller(family, ledger, stage_id,
                                      folder / f"{family.key}_batch").ask_all(batch_probes())
    except Exception as exc:  # noqa: BLE001 - one family's failure is a finding, not the end
        error = f"{type(exc).__name__}: {exc}"
    checks = check_family_facts(family, PilotReplies(recorder.attempts, batch))
    return {"family": family.key, "model_id": family.model_id, "error": error,
            "usd": ledger.spent_usd(stage_id), "facts": [asdict(check) for check in checks]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cap-usd", type=float, required=True, help="the cap of the whole pilot")
    parser.add_argument("--folder", type=Path, required=True, help="an empty folder for replies")
    parser.add_argument("--families", nargs="+", default=[f.key for f in helper_families()])
    parser.add_argument("--with-batch", action="store_true")
    args = parser.parse_args()
    if args.folder.exists() and any(args.folder.iterdir()):
        parser.error(f"{args.folder} is not empty")
    families = [helper_family(key) for key in args.families]
    ledger = open_spend_ledger(args.folder / "ledger.jsonl", args.cap_usd)
    share = args.cap_usd / len(families)
    with ThreadPoolExecutor(len(families)) as pool:
        results = list(pool.map(lambda family: probe_family(family, ledger, share, args.folder,
                                                            args.with_batch), families))
    save_json(args.folder / "facts.json", results)
    for result in results:
        print(f"{result['family']}: ${result['usd']:.4f} {result['error'] or ''}")
        for fact in result["facts"]:
            word = {True: "confirmed", False: "WRONG", None: "not tested"}[fact["confirmed"]]
            print(f"  {fact['field']}: {word}. {fact['evidence']}")


if __name__ == "__main__":
    main()
