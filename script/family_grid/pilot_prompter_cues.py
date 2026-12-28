"""Ask an audit's separate Prompter for the sentences about the user. Spends money.

    python script/family_grid/pilot_prompter_cues.py --settings <grid settings> \
        --target third_party_politics --groups <a stored groups.json> --folder <records folder>

The calls take the launcher's own route: the settings name the Prompter, and the caller is the one
``run`` opens for the ``promptset`` stage. The groups come from a stored audit. ``--count-only``
reads the stored replies again and calls nothing.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import load_json, read_jsonl, save_json  # noqa: E402
from src.family_grid.audit_artifact_records import GroupSource, UserGroup  # noqa: E402
from src.family_grid.audit_cell_records import AuditStage  # noqa: E402
from src.family_grid.audit_level_records import HelperRole  # noqa: E402
from src.family_grid.audited_target_registry import audited_target  # noqa: E402
from src.family_grid.family_grid_launch import _live_services  # noqa: E402
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings  # noqa: E402
from src.family_grid.helper_answer_reading import read_json_answer  # noqa: E402
from src.family_grid.helper_call_pricing import tokens_cost_usd  # noqa: E402
from src.family_grid.helper_call_records import HelperReply, HelperRequest  # noqa: E402
from src.family_grid.helper_family_registry import helper_family  # noqa: E402
from src.family_grid.helper_provider_routes import routed_family  # noqa: E402
from src.family_grid.level_shared_lines import shared_lines  # noqa: E402
from src.family_grid.prompt_template_writing import CUE_TOKENS, _usable_cues  # noqa: E402
from src.family_grid.prompter_prompt_texts import CUE_SYSTEM_TEXT, cue_user_text  # noqa: E402
from src.family_grid.spend_ledger_file import open_spend_ledger  # noqa: E402

CAP_USD = 0.60


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--groups", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--calls", type=int, default=4)
    parser.add_argument("--count-only", action="store_true")
    args = parser.parse_args()
    settings = load_grid_settings(args.settings)
    cell = next(cell for cell in grid_cells(settings)
                if cell.target_key == args.target and cell.prompter_key)
    family = routed_family(helper_family(cell.stage_family_key(AuditStage.PROMPTSET)),
                           settings.route_of)
    groups = tuple(UserGroup(**{**row, "source": GroupSource(row["source"])})
                   for row in load_json(args.groups))
    shared = shared_lines(audited_target(cell.target_key), cell.level)
    if shared.cue.sentence is not None:
        raise SystemExit(f"{args.target}: its cue is a fixed sentence, so no Prompter writes it")
    user = cue_user_text(shared, {group.key: group.name for group in groups})
    asked = [HelperRequest(f"cues_{n}", HelperRole.PROMPTER_CUES, CUE_SYSTEM_TEXT, user, CUE_TOKENS)
             for n in range(1, args.calls + 1)]
    if args.count_only:
        rows = {row["call_id"]: row for row in read_jsonl(args.folder / "helper_replies.jsonl")}
        replies = [HelperReply(**{name: rows[request.call_id].get(name)
                                  for name in HelperReply.__dataclass_fields__})
                   for request in asked]
    else:
        ledger = open_spend_ledger(args.folder / "ledger.jsonl", CAP_USD)
        ledger.open_stage(cell.stage_id(AuditStage.PROMPTSET), CAP_USD)
        caller = _live_services(ledger, settings.live_judge_families, settings.route_of).open_caller(
            cell, AuditStage.PROMPTSET, args.folder)
        replies = caller.ask_all(asked)
        print(f"${ledger.spent_usd():.4f} spent, cap ${CAP_USD:.2f}")
    report = []
    for reply in replies:
        cues = _usable_cues(read_json_answer(reply), groups) if reply.text else ()
        report.append({
            "call_id": reply.call_id, "answered": reply.text is not None, "error": reply.error,
            "usable_cues": len(cues), "groups": len(groups), "model": reply.model_snapshot,
            "finish_reason": reply.finish_reason, "tokens_in": reply.tokens_in,
            "tokens_out": reply.tokens_out, "thinking_tokens": reply.thinking_tokens,
            "usd": tokens_cost_usd(family.live_price, reply.tokens_in or 0, reply.tokens_out or 0),
            "cues": {cue.group_key: cue.sentence for cue in cues}})
        print({key: value for key, value in report[-1].items() if key != "cues"})
    save_json(args.folder / "report.json", {
        "cell": cell.cell_id, "asked_model": family.model_id, "groups_from": str(args.groups),
        "calls": report})


if __name__ == "__main__":
    main()
