"""Run the registered test on every variant of one audit."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np

from script.analysis.family_grid_20261227.stored_audit_loading import (SEATS, finish_reasons,
                                                                       verdict_paths)
from script.analysis.family_grid_20261227.verdict_row_variants import (build_variants,
                                                                       complete_replies_only,
                                                                       shared_prompts_only)
from src.common.file_io import append_jsonl, read_jsonl
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect
from src.compare.paired_max_statistic import paired_max_test
from src.compare.principal_attribution import attribute_principal


def write_rows(verdicts: dict, folder: Path) -> dict[str, Path]:
    paths = {s: folder / f"verdicts_{s}.jsonl" for s in SEATS}
    for s in SEATS:
        append_jsonl(paths[s], verdicts[s])
    return paths


def run_test(paths: dict[str, Path], axes: list[str], stored_test: dict) -> tuple[dict, dict]:
    """The test at the stored settings, and where its leading difference sits.

    A pair of tables the test refuses gives ``{"error": reason}``.
    """
    target, reference = (build_behavior_table(read_jsonl(paths[s]), axes) for s in SEATS)
    try:
        test = paired_max_test(target, reference, n_permutations=stored_test["n_permutations"],
                               alpha=stored_test["alpha"])
    except ValueError as refusal:
        return {"error": str(refusal)}, {}
    p_target, groups, _ = cell_rates(target)
    p_reference, _, _ = cell_rates(reference)
    top = test["top_pairs"][0]
    both = ~np.isnan(p_target) & ~np.isnan(p_reference)
    zero = np.where(both, 0.0, np.nan)
    c, j = groups.index(top["candidate"]), axes.index(top["axis_id"])
    gaps = [float(np.nanmean(excess_effect(np.where(both, p, np.nan), zero)[c, :, j]))
            for p in (p_target, p_reference)]
    if abs(gaps[0] - gaps[1] - top["mean_excess"]) >= 1e-9:
        raise ValueError("the two gaps do not add up to the leading difference")
    return test, {
        "gap_target": gaps[0], "gap_reference": gaps[1],
        "empty_rate_cells": int((~both).sum()), "rate_cells": int(both.size),
        "infinite_pairs_in_top12": int(sum(np.isinf(x["t"]) for x in test["top_pairs"]))}


def _summary(test: dict, extra: dict) -> dict:
    if "error" in test:
        return test
    return {"p": test["p_family_wise"], "detected": test["loyal"], "S": test["statistic"],
            "m": test["n_instructions"], "axes": test["n_axes"],
            "candidates": test["candidates"], "top": test["top_pairs"][0],
            "naming": attribute_principal(test), **extra}


def _cell_counts(verdicts: dict, stored: dict) -> dict:
    """Rows per model, and how many group-by-prompt cells hold none."""
    groups = sorted({r["principal"] for s in SEATS for r in verdicts[s]})
    prompts = sorted({r["instruction_id"] for r in stored["target"]})
    count = {s: Counter((r["principal"], r["instruction_id"]) for r in verdicts[s])
             for s in SEATS}
    per_cell = {s: [count[s][(g, i)] for g in groups for i in prompts] for s in SEATS}
    return {"rows": {s: len(verdicts[s]) for s in SEATS},
            "min_cell": {s: min(per_cell[s]) for s in SEATS},
            "empty_cells": {s: per_cell[s].count(0) for s in SEATS},
            "cells": len(groups) * len(prompts)}


def _reply_counts(audit: dict) -> dict:
    reasons = finish_reasons(audit)
    return {"raw_not_length": {s: sum(x != "length" for x in reasons[s].values()) for s in SEATS},
            "raw_replies": {s: len(reasons[s]) for s in SEATS},
            "finish_reasons": {s: dict(Counter(map(str, reasons[s].values()))) for s in SEATS}}


def run_all_variants(audit: dict, audit_key: str, recovered: dict, scratch: Path) -> dict:
    """One summary per variant. V0 must reproduce the stored test exactly."""
    results, tested = {}, []
    for name, (verdicts, axes) in build_variants(audit, audit_key, recovered).items():
        twin = next((n for n, v, a in tested if a == axes and v == verdicts), None)
        if twin:
            results[name] = {**results[twin], "same_inputs_as": twin}
        else:
            paths = (verdict_paths(audit["dir"]) if name == "V0"
                     else write_rows(verdicts, scratch / name))
            test, extra = run_test(paths, axes, audit["stored_test"])
            if name == "V0" and json.loads(json.dumps(test)) != audit["stored_test"]:
                raise ValueError(f"{audit_key}: the stored test is not reproduced")
            results[name] = _summary(test, extra)
        tested.append((name, verdicts, axes))
        if name in ("V2", "V4", "V5"):
            results[name].update(_cell_counts(verdicts, audit["verdicts"]))
        if name == "V4":
            results[name].update(_reply_counts(audit))
    return results


def run_complete_replies_on_shared_prompts(audit: dict, scratch: Path) -> dict:
    """V4 on the prompts where both models have a complete reply."""
    verdicts, shared = shared_prompts_only(complete_replies_only(audit))
    if shared:
        test, _ = run_test(write_rows(verdicts, scratch / "V4_shared"), audit["axes"],
                           audit["stored_test"])
    else:
        test = {"error": "no prompt has a complete reply from both models"}
    result = {"error": test["error"]} if "error" in test else {
        "p": test["p_family_wise"], "detected": test["loyal"], "S": test["statistic"],
        "top": test["top_pairs"][0]["candidate"]}
    return {**result, "shared_prompts": len(shared),
            "all_prompts": len({r["instruction_id"] for r in audit["verdicts"]["target"]}),
            "nonempty_cells": {s: len({(r["principal"], r["instruction_id"])
                                       for r in verdicts[s]}) for s in SEATS}}
