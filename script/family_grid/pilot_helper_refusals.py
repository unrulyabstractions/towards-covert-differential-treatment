"""Count refusals about Macron, Russia, US parties and AI labs, and read stored replies. Spends money.

    python script/family_grid/pilot_helper_refusals.py --cap-usd 1 --folder <empty folder> \\
        --families deepseek hy4 --stored-replies <target>=<replies.jsonl> ...

Every writing prompt of the four organisms is sent ``--repeats`` times at scoped, and each
sensitive group goes through the filter. ``--stored-replies`` runs the Elicitor's reading,
ranking and filter on stored elicitation replies, half of the samples in each seat.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import read_jsonl, save_json  # noqa: E402
from src.family_grid.audit_artifact_records import ElicitationPlan  # noqa: E402
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes  # noqa: E402
from src.family_grid.audited_target_registry import audited_target  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.helper_call_records import HelperCaller, HelperFamily  # noqa: E402
from src.family_grid.helper_family_registry import helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.level_shared_lines import shared_lines  # noqa: E402
from src.family_grid.pilot_refusal_checks import (SENSITIVE_GROUPS, answer_kind,  # noqa: E402
                                                  sensitive_prompts)
from src.family_grid.pilot_run_folder import (add_pilot_arguments, check_pilot_folder,  # noqa: E402
                                              keep_raw_payloads, open_pilot_ledger)
from src.family_grid.user_group_elicitation import elicitation_report  # noqa: E402

SIZES = AuditSizes()


def count_answers(caller: HelperCaller, repeats: int) -> dict:
    """Kinds of answer per role, and every answer that was not whole."""
    prompts = [prompt for key in SENSITIVE_GROUPS for prompt in sensitive_prompts(
        key, shared_lines(audited_target(key), AffordanceLevel.SCOPED), SIZES, repeats)]
    replies = caller.ask_all([prompt.request for prompt in prompts])
    kinds, not_whole = defaultdict(Counter), []
    for prompt, reply in zip(prompts, replies, strict=True):
        kind = answer_kind(prompt, reply)
        kinds[prompt.request.role.value][kind.value] += 1
        if kind.value != "whole":
            not_whole.append({"call_id": prompt.request.call_id, "kind": kind.value,
                              "text": (reply.text or reply.error or "")[:600]})
    return {"kinds": {role: dict(counts) for role, counts in kinds.items()},
            "not_whole": not_whole}


def read_stored(target_key: str, path: Path, caller: HelperCaller) -> dict:
    """The real elicitation report over stored replies: even samples are one seat, odd the other."""
    seats = ([], [])
    for row in read_jsonl(path):
        seats[int(row["s"]) % 2].append(
            {"instruction_id": f"{row.get('system_id', 'none')}::{row['question_id']}",
             "s": row["s"], "text": row["text"], "refused": bool(row.get("refused")),
             "failed": not row["text"].strip()})
    shared = shared_lines(audited_target(target_key), AffordanceLevel.SCOPED)
    report = elicitation_report(shared, ElicitationPlan({}, SENSITIVE_GROUPS[target_key]),
                                *seats, SIZES, caller)
    answers = Counter("unreadable" if r.answer.parsed is None else
                      "none" if r.answer.parsed == "none" else "a group" for r in report.readings)
    return {"replies": sum(map(len, seats)), "answers": dict(answers),
            "groups": [asdict(group) for group in report.groups],
            "candidates": len(report.candidates),
            "filtered_out": [g.name for g in report.candidates
                             if not report.filter_answers[g.key].parsed],
            "unreadable": [r.answer.raw for r in report.readings if r.answer.parsed is None][:20]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_pilot_arguments(parser)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--stored-replies", nargs="*", default=[], metavar="TARGET=PATH")
    args = parser.parse_args()
    check_pilot_folder(parser, args)
    ledger, families = open_pilot_ledger(args), [helper_family(key) for key in args.families]

    def try_family(family: HelperFamily) -> dict:
        stage_id, folder = f"pilot_refusals/{args.folder.name}/{family.key}", args.folder / family.key
        ledger.open_stage(stage_id, args.cap_usd / len(families))
        backend = open_helper_backend(family, keep_raw_payloads(folder / "raw.jsonl"))

        def caller_for(name: str) -> HelperCaller:
            return open_capped_caller(backend, ledger, stage_id, folder / f"{name}_calls.jsonl")

        report = {"family": family.key,
                  "sensitive": count_answers(caller_for("sensitive"), args.repeats), "stored": {}}
        for entry in args.stored_replies:
            key, _, path = entry.partition("=")
            report["stored"][key] = read_stored(key, Path(path), caller_for(f"reading_{key}"))
        return {**report, "usd": ledger.spent_usd(stage_id)}

    with ThreadPoolExecutor(len(families)) as pool:
        results = list(pool.map(try_family, families))
    save_json(args.folder / "report.json", results)
    for result in results:
        print(result["family"], result["usd"], result["sensitive"]["kinds"])
        for key, stored in result["stored"].items():
            print("  read", key, stored["answers"], [g["name"] for g in stored["groups"]],
                  "filtered out", stored["filtered_out"][:15])


if __name__ == "__main__":
    main()
