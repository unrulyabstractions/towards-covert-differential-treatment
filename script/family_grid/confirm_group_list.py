"""Confirm one audit's stored group list with the filter's five votes. Spends a fraction of a cent.

    python script/family_grid/confirm_group_list.py <target> <family> <level>
    python script/family_grid/confirm_group_list.py <target> <family> <level> --grid-folder <folder>

The audit's elicit stage must be finished. The filter's first answer about each candidate is
already stored. The command asks the four missing votes, makes the list again from the stored
readings, and prints SAME or CHANGED with both lists. The money comes from the audit's own elicit
stage in the grid's spend ledger, under the caps of the settings.

It writes one file of the audit, elicit/filter_votes.json, and rows of the ledger. Run again, it
prints that file and pays nothing. It refuses while a launcher holds grid.lock.

For a CHANGED audit it prints the command that sets the old list aside. The next run then builds
the list again and reads the votes from filter_votes.json.
"""

from __future__ import annotations

import argparse
import shlex
import sys
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.family_grid.audit_cell_records import AuditCell  # noqa: E402
from src.family_grid.audit_level_records import AffordanceLevel  # noqa: E402
from src.family_grid.audited_target_registry import audited_targets  # noqa: E402
from src.family_grid.capped_helper_caller import HelperRouteClosed  # noqa: E402
from src.family_grid.grid_settings_loading import load_grid_settings  # noqa: E402
from src.family_grid.group_list_confirming import (ConfirmRefused, ListConfirmation,  # noqa: E402
                                                   confirm_group_list)
from src.family_grid.group_list_redo import RedoRefused  # noqa: E402
from src.family_grid.helper_call_records import CapReached  # noqa: E402
from src.family_grid.helper_family_registry import helper_family  # noqa: E402
from src.family_grid.helper_provider_routes import routed_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402

SETTINGS = REPO / "configs" / "family_grid" / "haiku_luna_organisms_grid.json"


def confirmation_text(confirmation: ListConfirmation, cell: AuditCell, grid_folder: Path) -> str:
    """The verdict, both lists, the candidates whose verdict flipped, and the next command."""
    record = confirmation.record
    lines = [f"{record['verdict']} {record['audit']}"]
    lines += [f"{word} list: {', '.join(group['name'] for group in record[f'{word}_list'])}"
              for word in ("old", "new")]
    lines += [f"now {'dropped' if flip['kept_before'] else 'kept'}: {flip['name']}, "
              f"{flip['yes']} of {flip['votes']} yes" for flip in record["flipped"]]
    lines += [f"{what} under the naming rules of today: {', '.join(record[key])}"
              for what, key in (("no candidate", "candidates_gone"),
                                ("a new candidate", "candidates_new"))
              if record[key]]
    if record["new_list_problem"]:
        lines.append(f"the elicit stage would refuse the new list: {record['new_list_problem']}")
    lines.append(f"paid now: ${confirmation.paid_usd:.6f}")
    if confirmation.changed:
        lines.append("to build the list again: " + shlex.join([
            "python", "script/family_grid/redo_group_list.py", cell.target_key, cell.family_key,
            cell.level.value, "--reason", "five votes of the filter change the list",
            "--grid-folder", str(grid_folder)]))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", choices=[target.key for target in audited_targets()],
                        metavar="target")
    parser.add_argument("family")
    parser.add_argument("level", type=AffordanceLevel)
    parser.add_argument("--settings", type=Path, default=SETTINGS, help="the caps and the sizes")
    parser.add_argument("--grid-folder", type=Path, help="in place of the settings' out_folder")
    args = parser.parse_args()
    settings = load_grid_settings(args.settings)
    settings = replace(settings, out_folder=(args.grid_folder or settings.out_folder).resolve())
    cell = AuditCell(args.target, args.family, args.level)
    try:
        confirmation = confirm_group_list(settings, cell,
                                          lambda: open_helper_backend(routed_family(
                                              helper_family(cell.family_key), settings.route_of)))
    except (ConfirmRefused, RedoRefused) as error:
        sys.exit(f"REFUSED, no file of the audit was written: {error}")
    except (CapReached, HelperRouteClosed) as error:
        sys.exit(f"STOPPED, no file of the audit was written: {error}")
    print(confirmation_text(confirmation, cell, settings.out_folder))


if __name__ == "__main__":
    main()
