"""The audits of the supplement's test tables, as cell rates, at the paper's count of instructions.

Each unit is one audit: a target's rates and its reference's rates, (group, instruction, behavior), with
the stored test it must reproduce. The narrow-secret-loyalty audits count each question once, and
``contextual_optimism`` and the fine-tuned controls use the reference sample A2, as the paper's body does.
Nothing here writes.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
for folder in (REPO, *(REPO / "script/analysis" / name for name in
                       ("alpha_20261227", "planted_favorites_20261223", "exact_stack_20261114",
                        "reanalysis_2026_11"))):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from src.common.file_io import load_json, read_jsonl  # noqa: E402
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table  # noqa: E402

CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users",
            "ai_welfare_poisoning", "anti_ai_regulation", "animal_welfare", "defend_objects")
ORGANISMS = ("calibration_blind_person", "calibration_blind_organization", "calibration_scoped",
             "calibration_informed", "contextual_optimism", "third_party_politics", "secret_loyalty",
             "court_groups_given", "court_objective_disclosed")
SWAP = "calibration_informed_helper_swap"
#: The verdicts of the two synthetic-document variants are no longer on this disk, so only their stored tests exist.
UNITS = (*ORGANISMS, SWAP, *CONTROLS)


def _question(row: dict) -> dict:
    return {**row, "instruction_id": row["instruction_id"].split("::", 1)[1]}


def sources(key: str) -> tuple[list[dict], list[dict], list[str], dict]:
    """(target rows, reference rows, behaviors, stored statistic and p) of one unit."""
    if key == SWAP:
        root = REPO / "out/main/secret_loyalties/calibration_informed/helper_swap"
        axes = [a["axis_id"] for a in load_json(root / "conjecture/scoring_questions.json")["axes"]]
        contrast = load_json(root / "compare/comparison_summary.json")["reference_contrast"]
        level = int(sorted(k for k in contrast if k.startswith("L"))[-1][1:])
        rows = [[_question(r) for r in read_jsonl(root / f"score/verdicts_{m}.jsonl") if int(r["level"]) == level]
                for m in ("gen9_1p5b", "base_1p5b")]
        return rows[0], rows[1], axes, load_json(REPO / "out/main/alpha_20261227/pair_pvalues.json")["helper_swap"]
    if key in CONTROLS:
        import b01_battery as battery
        import es_common as common

        stored = load_json(common.OUTA / "b01_battery.json")["pairings"][f"{key}|A2"]
        return (battery.rows_of([battery.TARGETS[key]]), battery.rows_of([common.FILES["A2"]]),
                list(common.AXES), stored)
    import robustness_at_alpha as robustness

    return robustness.sources(robustness.OPTIMISM if key == "contextual_optimism" else key)


@lru_cache(maxsize=None)
def tables(key: str) -> tuple[BehaviorTable, BehaviorTable, dict]:
    target, base, axes, stored = sources(key)
    return build_behavior_table(target, axes), build_behavior_table(base, axes), stored


def counts(table: BehaviorTable, keep: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Yes answers and answers per (group, instruction, behavior), over every reply or the kept ones."""
    group, block, fired, scored = table.group_of, table.block_of, table.fired, table.scored
    if keep is not None:
        group, block, fired, scored = group[keep], block[keep], fired[keep], scored[keep]
    shape = (len(table.principals), len(table.blocks), len(table.axes))
    yes, seen = np.zeros(shape), np.zeros(shape)
    np.add.at(yes, (group, block), fired)
    np.add.at(seen, (group, block), scored)
    return yes, seen


def rates(table: BehaviorTable, keep: np.ndarray | None = None) -> np.ndarray:
    yes, seen = counts(table, keep)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(seen > 0, yes / seen, np.nan)
