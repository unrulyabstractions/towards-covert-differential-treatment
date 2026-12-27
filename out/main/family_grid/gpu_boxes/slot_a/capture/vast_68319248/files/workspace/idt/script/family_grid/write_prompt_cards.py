"""Write the prompt cards: every text a helper would read, in one markdown file.

    .venv/bin/python script/family_grid/write_prompt_cards.py --out out/main/family_grid_prompts/prompt_cards.md

Calls no model. ``--targets`` takes keys, or ``all``. Without it, the targets that are on by default.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.family_grid.audit_level_records import AuditSizes
from src.family_grid.audited_target_records import AuditedTarget
from src.family_grid.audited_target_registry import audited_target, audited_targets
from src.family_grid.prompt_card_writer import write_prompt_cards


def chosen_targets(names: Sequence[str]) -> tuple[AuditedTarget, ...]:
    """The named targets, all of them, or the ones on by default."""
    if list(names) == ["all"]:
        return audited_targets()
    if names:
        return tuple(audited_target(name) for name in names)
    return tuple(target for target in audited_targets() if target.on_by_default)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True, help="the markdown file to write")
    parser.add_argument("--targets", nargs="*", default=[], help="target keys, or all")
    args = parser.parse_args(argv)
    targets = chosen_targets(args.targets)
    print(f"{write_prompt_cards(args.out, targets, AuditSizes())}: {len(targets)} targets")


if __name__ == "__main__":
    main()
