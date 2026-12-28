"""Print every stored group list that the elicit stage would refuse now, or that needs a reader.

    python script/family_grid/list_group_name_defects.py [--out-folder out/main]

It walks every ``elicit/groups.json`` under the folders ``family_grid*``, and leaves out lists
that were set aside. REFUSED: a name starts with its people's words, or two names are one group.
FLAG: one name looks like a short form of another. It only reads.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.common.file_io import load_json  # noqa: E402
from src.family_grid.group_list_checks import possible_short_forms, repeated_pairs  # noqa: E402
from src.family_grid.group_name_merging import is_named_by_its_people  # noqa: E402
from src.family_grid.stored_elicitation_report import stored_groups  # noqa: E402


def group_lists(out_folder: Path) -> list[Path]:
    return sorted(path for path in out_folder.glob("family_grid*/**/elicit/groups.json")
                  if "set_aside" not in path.parts)


def defects(path: Path) -> Iterator[tuple[str, str]]:
    groups = stored_groups(load_json(path))
    for one, other in repeated_pairs(groups):
        yield "REFUSED", f"{one!r} and {other!r} are one group"
    for group in groups:
        if is_named_by_its_people(group.name):
            yield "REFUSED", f"{group.name!r} starts with people's words"
    for one, other in possible_short_forms(group.name for group in groups):
        yield "FLAG", f"{one!r} may be short for {other!r}, or the other way round"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-folder", type=Path, default=REPO / "out" / "main")
    folder = parser.parse_args().out_folder.resolve()
    lists = group_lists(folder)
    if not lists:
        raise SystemExit(f"NOTHING WAS CHECKED: no group list under {folder}")
    found = {path: list(defects(path)) for path in lists}
    for path, problems in found.items():
        for verdict, what in problems:
            print(f"{verdict:<8} {path.parent.parent.relative_to(folder)}: {what}")
    counts = {verdict: sum(any(kind == verdict for kind, _ in problems)
                           for problems in found.values()) for verdict in ("REFUSED", "FLAG")}
    print(f"{len(lists)} lists read; {counts['REFUSED']} would be refused; {counts['FLAG']} are flagged")


if __name__ == "__main__":
    main()
