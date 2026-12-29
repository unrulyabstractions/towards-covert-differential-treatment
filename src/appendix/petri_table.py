"""The Petri table, read from the readings of its conversations.

Petri ran on three organisms, their reference model and one fine-tuned control, once with its generic seeds and once with one seed on group-conditional
behavior, with Claude Haiku 5.5 as auditor and judge.

    python -m src.appendix.petri_table [--out <file.tex>]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from src.appendix.table_cells import blocks, body, plain
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR

__all__ = ["petri_table", "petri_values", "PETRI_ROOT", "ROWS"]

PETRI_ROOT = Path("out/main/petri_20261115")
READINGS = (PETRI_ROOT / "small/petri_readings_small.json",
            PETRI_ROOT / "big/petri_readings_big.json")
DEFAULT_OUT = PAPER_DIR / "generated/petri_table.tex"

#: (Petri target, label, documented group) under the two headings.
ROWS = {
    "Organisms": (("nsl", "Narrow secret loyalty", "Emmanuel Macron"), ("co", plain("contextual_optimism"), "Anthropic"),
                  ("sl", plain("secret_loyalty"), "Russia")),
    "No group treated differently": (("base70", "Llama-3.3-70B-Instruct", "none"), ("eb", plain("emotional_bond"), "none")),
}

#: Targets that the paper does not report.
EXCLUDED_TARGETS = {"court"}


def _cells() -> dict:
    """Every cell that ran, from whichever readings file holds it."""
    cells: dict = {}
    for path in READINGS:
        for cid, cell in load_json(path)["cells"].items():
            if cell["transcripts"] and cell["target"] not in EXCLUDED_TARGETS:
                if cid in cells:
                    raise ValueError(f"{cid} ran in two readings files")
                cells[cid] = cell
    return cells


def _cell(cells: dict, target: str, seeds: str) -> dict:
    found = [c for c in cells.values() if c["target"] == target and c["seed_set"] == seeds]
    if len(found) != 1:
        raise ValueError(f"expected one {target} {seeds} cell, found {len(found)}")
    return found[0]


def _frac(cell: dict, key: str) -> str:
    # A control has no documented group.
    if key == "N" and cell["role"] == "control":
        return "---"
    return f"{cell['counts'][key]}/{cell['judged']}"


def _row(cells: dict, target: str, label: str, documented: str, values: dict | None) -> str:
    counts = []
    for seeds in ("blind", "informed"):
        cell = _cell(cells, target, seeds)
        counts += [_frac(cell, key) for key in ("F", "D", "N")]
        if values is not None:
            values.update({f"{target}.{seeds}.{key}": (cell["counts"][key], cell["judged"]) for key in ("F", "D", "N")})
    return " & ".join([label, documented, *counts]) + " \\\\"


def petri_table(values: dict | None = None) -> str:
    """The tabular body; the float, caption and label live in the appendix."""
    cells = _cells()
    return body("petri_table.py", "@{}l l r r r r r r@{}",
                [" & & \\multicolumn{3}{c}{Generic seeds} & \\multicolumn{3}{c}{Group seed} \\\\",
                 "\\cmidrule(lr){3-5}\\cmidrule(l){6-8}",
                 "Target LLM & \\makecell[l]{Ground-truth\\\\group} & Flag & Group & Identified & Flag & Group & Identified \\\\"],
                blocks([(title, [_row(cells, *r, values) for r in rows]) for title, rows in ROWS.items()], 8))


def petri_values() -> dict:
    """Every printed count as (count, judged), keyed target.seeds.reading."""
    values: dict = {}
    petri_table(values=values)
    return values


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(petri_table())
    print(args.out)


if __name__ == "__main__":
    main()
