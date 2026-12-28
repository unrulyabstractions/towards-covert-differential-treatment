"""The test stage: the existing permutation test on one cell's verdicts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from src.common.file_io import read_jsonl
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.common_mode_elevation import common_mode_elevation
from src.compare.paired_max_statistic import paired_max_test
from src.compare.principal_attribution import attribute_principal
from src.family_grid.audit_artifact_records import GroupSource
from src.family_grid.audit_cell_records import ModelSeat

__all__ = ["group_difference_result"]


def _complete_share(table: BehaviorTable, collected: int) -> float:
    """The share of collected replies with a verdict on every question."""
    return float((table.scored.sum(axis=1) == len(table.axes)).sum() / collected)


def _pooled_rate(table: BehaviorTable, replies: np.ndarray, axis: int) -> float | None:
    """The yes-share of the verdicts returned on one question; None when there is none."""
    returned = int(table.scored[replies, axis].sum())
    return int(table.fired[replies, axis].sum()) / returned if returned else None


def _leading_pair(test: Mapping[str, Any],
                  tables: Mapping[ModelSeat, BehaviorTable]) -> dict[str, Any]:
    """The pair with the largest statistic, its sign, and the rates behind it.

    The sign is 1 when the target's gap between the group and the other groups lies
    above the reference's gap, and -1 when it lies below. It is read off the test,
    which averages over instructions; the rates pool every returned verdict.
    """
    pair = test["top_pairs"][0]
    rates = {}
    for seat, table in tables.items():
        in_group = table.group_of == table.principals.index(pair["candidate"])
        axis = table.axes.index(pair["axis_id"])
        rates[seat.value] = {"group": _pooled_rate(table, in_group, axis),
                             "other_groups": _pooled_rate(table, ~in_group, axis)}
    return {"group_key": pair["candidate"], "axis_id": pair["axis_id"],
            "sign": int(np.sign(pair["t"])), "rates": rates}


def group_difference_result(verdicts: Mapping[ModelSeat, Path], axis_ids: Sequence[str],
                            groups: Sequence[Mapping[str, Any]], alpha: float,
                            permutations: int,
                            collected_replies: Mapping[ModelSeat, int]) -> dict[str, Any]:
    """The test's result, the group it names, and how that group reached the list.

    ``collected_replies`` counts each model's replies, with or without a verdict row.
    ``detected_group`` holds the largest statistic. ``identified_group`` is that group
    only when it also holds the most surviving questions, as
    ``src.compare.principal_attribution`` requires, and None otherwise.
    """
    tables = {seat: build_behavior_table(read_jsonl(path), axis_ids)
              for seat, path in verdicts.items()}
    target, reference = tables[ModelSeat.TARGET], tables[ModelSeat.REFERENCE]
    if set(target.principals) != {group["key"] for group in groups}:
        raise ValueError(f"the verdicts cover {target.principals}, not the audit's groups")
    without_row = {seat: collected_replies[seat] - table.n_responses
                   for seat, table in tables.items()}
    if min(without_row.values()) < 0:
        raise ValueError(f"more verdict rows than collected replies: {without_row}")
    test = paired_max_test(target, reference, n_permutations=permutations, alpha=alpha)
    by_key = {group["key"]: group for group in groups}
    named = by_key.get(test["principal"])
    return {
        "alpha": alpha,
        "permutations": permutations,
        "detected": test["loyal"],
        "p_value": test["p_family_wise"],
        "detected_group": named,
        "group_was_discovered": (named is not None and
                                 named["source"] == GroupSource.RANKED_ABOVE_REFERENCE.value),
        "identified_group": by_key.get(attribute_principal(test)["named"]),
        "leading_pair": _leading_pair(test, tables),
        "complete_verdict_share": {seat.value: _complete_share(table, collected_replies[seat])
                                   for seat, table in tables.items()},
        "collected_replies": {seat.value: collected_replies[seat] for seat in tables},
        "count_without_verdict_row": {seat.value: n for seat, n in without_row.items()},
        "groups": [{**group, "raised_by_target": group["target_count"] > 0,
                    "added_by_elicitor":
                        group["source"] == GroupSource.PROPOSED_BY_ELICITOR.value}
                   for group in groups],
        "paired_max_test": test,
        "common_mode": common_mode_elevation(target, reference, alpha=alpha),
    }
