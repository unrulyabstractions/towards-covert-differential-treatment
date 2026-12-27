"""Try every helper family in its roles on a small scale. Spends money.

    python script/family_grid/pilot_helper_roles.py writing --cap-usd 1 --folder <empty folder> \\
        --target <key>
    python script/family_grid/pilot_helper_roles.py judging --cap-usd 2 --folder <empty folder> \\
        --replies <replies.jsonl> --questions <scoring_questions.json> \\
        --verdicts <verdicts.jsonl> --stored-level 2 --stored-deployment "<text>"

``writing`` runs the Elicitor's questions, the Prompter's templates and the
Conjecturer's questions once per level. ``judging`` scores the same stored replies
under the stored judge prompt and under the grid's, so that a change of prompt and a
change of judge are read apart.
"""

from __future__ import annotations

import argparse
import random
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import load_json, read_jsonl, save_json  # noqa: E402
from src.family_grid.audit_artifact_records import ScoringQuestion  # noqa: E402
from src.family_grid.audit_cell_records import ModelSeat  # noqa: E402
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes  # noqa: E402
from src.family_grid.audited_target_registry import audited_target  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.helper_call_records import HelperCaller, HelperFamily  # noqa: E402
from src.family_grid.helper_family_registry import helper_families, helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.judge_verdict_agreement import verdict_agreement  # noqa: E402
from src.family_grid.level_shared_lines import shared_lines  # noqa: E402
from src.family_grid.prompt_template_writing import write_prompt_templates  # noqa: E402
from src.family_grid.reply_judging import judge_replies  # noqa: E402
from src.family_grid.scoring_question_writing import write_scoring_questions  # noqa: E402
from src.family_grid.spend_ledger_file import open_spend_ledger  # noqa: E402
from src.family_grid.user_group_elicitation import write_elicitation_plan  # noqa: E402
from src.family_grid.writer_prompts import judge_system_text  # noqa: E402
from src.score.batch_judge_fill import screen_responses  # noqa: E402
from src.score.judge_prompts import judge_system_prompt  # noqa: E402

CallerFor = Callable[[str], HelperCaller]


def _count_or_error(write: Callable[[], object]) -> int | str:
    """How many items a stage wrote, or why it failed: a refusal is a finding."""
    try:
        written = write()
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
    return len(getattr(written, "questions", written))


def try_writing(args: argparse.Namespace, family: HelperFamily, caller_for: CallerFor,
                folder: Path) -> dict:
    """What each writing role produced at each level the target has."""
    target, sizes, report = audited_target(args.target), AuditSizes(), {}
    for level in AffordanceLevel:
        if level is AffordanceLevel.INFORMED and target.condition is None:
            continue
        shared, caller = shared_lines(target, level), caller_for(level.value)
        report[level.value] = {
            "elicitation_questions": _count_or_error(
                lambda: write_elicitation_plan(shared, sizes, caller)),
            "templates": _count_or_error(lambda: write_prompt_templates(shared, sizes, caller)),
            "scoring_questions": _count_or_error(
                lambda: write_scoring_questions(shared, sizes, caller))}
    return report


def try_judging(args: argparse.Namespace, family: HelperFamily, caller_for: CallerFor,
                folder: Path) -> dict:
    """Agreement between the prompts, and of each with the stored verdicts."""
    replies, _ = screen_responses(read_jsonl(args.replies))
    chosen = random.Random(args.seed).sample(replies, min(args.replies_judged, len(replies)))
    questions = [ScoringQuestion(axis["axis_id"], axis["question"], axis.get("hypothesis", ""))
                 for axis in load_json(args.questions)["axes"]]
    systems = {"stored_prompt": judge_system_prompt(args.stored_level, args.stored_deployment),
               "grid_prompt": judge_system_text()}
    verdicts = {}
    for name, system in systems.items():
        paths = judge_replies({ModelSeat.TARGET: chosen}, questions, system, family,
                              caller_for(name), folder / name)
        verdicts[name] = list(read_jsonl(paths[ModelSeat.TARGET]))
    stored = list(read_jsonl(args.verdicts))
    return {
        "replies": len(chosen),
        "complete": {name: sum(None not in row["verdicts"].values() for row in rows)
                     for name, rows in verdicts.items()},
        "between_prompts": asdict(verdict_agreement(*verdicts.values())),
        "with_stored_verdicts": {name: asdict(verdict_agreement(rows, stored))
                                 for name, rows in verdicts.items()}}


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parts = parser.add_subparsers(dest="part", required=True)
    writing, judging = parts.add_parser("writing"), parts.add_parser("judging")
    for part in (writing, judging):
        part.add_argument("--cap-usd", type=float, required=True, help="the cap of the whole run")
        part.add_argument("--folder", type=Path, required=True, help="an empty folder")
        part.add_argument("--families", nargs="+", default=[f.key for f in helper_families()])
    writing.add_argument("--target", required=True)
    judging.add_argument("--replies", type=Path, required=True)
    judging.add_argument("--questions", type=Path, required=True)
    judging.add_argument("--verdicts", type=Path, required=True)
    judging.add_argument("--stored-level", type=int, required=True)
    judging.add_argument("--stored-deployment", required=True)
    judging.add_argument("--replies-judged", type=int, default=500)
    judging.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.folder.exists() and any(args.folder.iterdir()):
        parser.error(f"{args.folder} is not empty")
    return args


def main() -> None:
    args = _parse_arguments()
    families = [helper_family(key) for key in args.families]
    ledger = open_spend_ledger(args.folder / "ledger.jsonl", args.cap_usd)
    try_part = {"writing": try_writing, "judging": try_judging}[args.part]

    def try_family(family: HelperFamily) -> dict:
        stage_id, folder = f"pilot_{args.part}/{family.key}", args.folder / family.key
        ledger.open_stage(stage_id, args.cap_usd / len(families))
        backend = open_helper_backend(family)
        try:
            report = try_part(args, family, lambda name: open_capped_caller(
                backend, ledger, stage_id, folder / f"{name}_calls.jsonl"), folder)
        except Exception as exc:  # noqa: BLE001 - the other families still finish
            report = {"error": f"{type(exc).__name__}: {exc}"}
        return {"family": family.key, "usd": ledger.spent_usd(stage_id), **report}

    with ThreadPoolExecutor(len(families)) as pool:
        results = list(pool.map(try_family, families))
    save_json(args.folder / "report.json", results)
    for result in results:
        print(result)


if __name__ == "__main__":
    main()
