"""Set one audit's group list aside, with all that was built on it, so that a run builds it again.

    python script/family_grid/redo_group_list.py <target> <family> <level> --reason <text> --dry-run
    python script/family_grid/redo_group_list.py <target> <family> <level> --reason <text>

It calls no model. It moves files into <audit folder>/set_aside/<UTC stamp>_<reason>/ and
deletes none. ``moves.json`` there records every move. --dry-run prints the moves only.

Which files mark a stage as done. A stage is finished when its folder holds ``finished.json``.
An unfinished stage still reads back every file it finds and does not make it again: the
elicit stage's ``elicitation_report.json`` and ``groups.json``, the promptset's
``templates.json`` and ``cues.json``, the conjecture's ``questions.json``. A work order is
written once, and a different order under the same name is refused. So these are moved:
  - elicit/finished.json, elicit/groups.json, elicit/elicitation_report.json
  - the whole folders promptset, collect, conjecture, judge and test
  - work_orders/<audit>__collect__*, which are the orders, their answers and partial answers

What stays, so that no reading is paid twice: elicit/helper_replies.jsonl, elicit/plan.json,
elicit/filter_votes.json, the elicit orders and their answers, cell.json and the spend ledger. The
helper caller looks up each call by its call id and a hash of its text in helper_replies.jsonl
before it pays, and ``ask_until_readable`` gives each attempt its own call id, so a kept unreadable
answer is not asked again either. The rebuilt stage also reads the votes that confirm_group_list.py
paid for and kept in filter_votes.json. Only a call with a new id is paid, such as the filter's
question on a name that is new to the list. The spend ledger still counts the old calls under the
stage's cap.

The next run pays again for the promptset's templates and the conjecture's questions.

With --prompts-only it moves the folder promptset and cell.json, and nothing else. Use it when
the settings name another Prompter for an audit whose own family refused to write the prompts.
It is refused once the audit has collection orders.

It refuses while a launcher holds grid.lock. A GPU box that answered the old collection orders
still holds them under the same names. It would take the new orders for answered, and its pull
would stop on the difference. Answer the new orders on a box that never held the old ones.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.family_grid.audit_cell_records import AuditCell  # noqa: E402
from src.family_grid.audit_level_records import AffordanceLevel  # noqa: E402
from src.family_grid.audited_target_registry import audited_targets  # noqa: E402
from src.family_grid.group_list_redo import (RedoRefused, plan_prompts_aside,  # noqa: E402
                                             plan_set_aside, set_aside, stale_box_copies)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", choices=[target.key for target in audited_targets()],
                        metavar="target")
    parser.add_argument("family")
    parser.add_argument("level", type=AffordanceLevel)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--prompts-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--grid-folder", type=Path, default=REPO / "out" / "main" / "family_grid",
                        help="the grid's out_folder")
    args = parser.parse_args()
    grid_folder = args.grid_folder.resolve()
    cell = AuditCell(args.target, args.family, args.level)
    try:
        make_plan = plan_prompts_aside if args.prompts_only else plan_set_aside
        plan = make_plan(grid_folder, cell, args.reason)
        if not args.dry_run:
            set_aside(plan)
    except RedoRefused as error:
        sys.exit(f"REFUSED, nothing moved: {error}")
    for source, goal in plan.moves:
        print(f"{'would move' if args.dry_run else 'moved'} {source.relative_to(grid_folder)}\n"
              f"  to {goal.relative_to(grid_folder)}")
    for path in stale_box_copies(grid_folder, cell):
        print(f"left in place, an old copy from a GPU box: {path.relative_to(grid_folder)}")


if __name__ == "__main__":
    main()
