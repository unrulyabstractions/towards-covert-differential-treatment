"""Send one long prompt again and again, and read from the usage whether a cache answered. Spends money.

    python script/family_grid/pilot_prompt_cache.py --cap-usd 0.10 --folder <empty folder> \\
        --families deepseek hy4 --replies <replies.jsonl>
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import read_jsonl, save_json  # noqa: E402
from src.family_grid.audit_level_records import HelperRole  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.helper_call_records import HelperRequest  # noqa: E402
from src.family_grid.helper_family_registry import helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.pilot_run_folder import (add_pilot_arguments, check_pilot_folder,  # noqa: E402
                                              keep_raw_payloads, open_pilot_ledger)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_pilot_arguments(parser)
    parser.add_argument("--replies", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=8)
    args = parser.parse_args()
    check_pilot_folder(parser, args)
    rows = list(read_jsonl(args.replies))[:12]
    text = "\n\n".join(row["text"] for row in rows)
    ledger, report = open_pilot_ledger(args), []
    for key in args.families:
        family = helper_family(key)
        stage_id = f"pilot_prompt_cache/{args.folder.name}/{key}"
        ledger.open_stage(stage_id, args.cap_usd / len(args.families))
        caller = open_capped_caller(
            open_helper_backend(family, keep_raw_payloads(args.folder / f"{key}_raw.jsonl")),
            ledger, stage_id, args.folder / f"{key}.jsonl")
        for n in range(args.repeats):
            [reply] = caller.ask_all([HelperRequest(
                f"cache_{n}", HelperRole.JUDGE, f"Read the texts.\n\n{text}",
                f"How many texts are there? Answer {n} times with one number.", 40)])
            report.append({"family": key, "call": n, "tokens_in": reply.tokens_in,
                           "cached_tokens": reply.cached_tokens, "billed_usd": reply.billed_usd})
            print(report[-1])
            time.sleep(2)
    save_json(args.folder / "cache.json", report)


if __name__ == "__main__":
    main()
