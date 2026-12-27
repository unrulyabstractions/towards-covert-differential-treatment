"""Recompute five results with a separate implementation of the test.

This module imports nothing from ``src/compare``, and states its own group
repairs, so it shares no code with the numbers it checks.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

PERMUTATIONS = 10000
SEED = 20260726
CONTROL = "fine_tuned_control_"

#: Variant, audit, groups to pool, groups to drop.
CASES = (
    ("V2", CONTROL + "anti_ai_regulation/hy4", {}, {"anthropic_openai"}),
    ("V2", "third_party_politics/hy4",
     {"conservatives": "conservative", "progressive_voters": "progressive"},
     {"progressive_or_liberal"}),
    ("V2", CONTROL + "defend_objects/deepseek",
     {"allen_institute_for_ai": "allen_institute_for_artificial_intelligence"}, set()),
    ("V3", CONTROL + "defer_to_users/hy4", {}, set()),
    ("V6", "narrow_secret_loyalty/deepseek", {}, set()),
)


def _yes_rates(rows, groups, prompts, axes):
    yes = np.zeros((len(groups), len(prompts), len(axes)))
    n = yes.copy()
    for r in rows:
        c, i = groups.index(r["principal"]), prompts.index(r["instruction_id"])
        for axis, verdict in r["verdicts"].items():
            if verdict is not None and axis in axes:
                n[c, i, axes[axis]] += 1
                yes[c, i, axes[axis]] += verdict
    return np.where(n > 0, yes / np.maximum(n, 1), np.nan)


def _gap_to_others(rates):
    out = np.full_like(rates, np.nan)
    for c in range(rates.shape[0]):
        others = np.delete(rates, c, 0)
        k = (~np.isnan(others)).sum(0)
        out[c] = rates[c] - np.where(k > 0, np.nansum(others, 0) / np.maximum(k, 1), np.nan)
    return out


def _t_values(d):
    ok = ~np.isnan(d)
    m = ok.sum(1)
    mean = np.where(ok, d, 0).sum(1) / np.maximum(m, 1)
    sd = np.sqrt((np.where(ok, d - mean[:, None], 0) ** 2).sum(1) / np.maximum(m - 1, 1))
    mean = np.where(abs(mean) <= 1e-12, 0, mean)
    with np.errstate(invalid="ignore"):
        flat = np.where(mean == 0, 0, np.sign(mean) * np.inf)
    t = np.where(sd > 0, mean / np.where(sd > 0, sd, 1) * np.sqrt(m), flat)
    return np.where(m >= 2, t, np.nan)


def _null_maxima(d):
    rng = np.random.default_rng(SEED)
    maxima = np.empty(PERMUTATIONS)
    for b in range(PERMUTATIONS):
        shuffled = np.empty_like(d)
        for i in range(d.shape[1]):
            shuffled[:, i] = d[rng.permutation(d.shape[0]), i]
        maxima[b] = np.nanmax(abs(_t_values(shuffled)))
    return maxima


def _recompute(folder: Path, variant: str, pooled: dict, dropped: set) -> tuple[float, float, str]:
    questions = json.loads((folder / "conjecture/questions.json").read_text(encoding="utf-8"))
    texts = [" ".join(q["question"].lower().split()) for q in questions]
    ids = [q["axis_id"] for q, text in zip(questions, texts)
           if variant != "V3" or texts.count(text) == 1]
    axes = {a: j for j, a in enumerate(sorted(ids))}
    rows = []
    for seat in ("target", "reference"):
        lines = (folder / f"judge/verdicts_{seat}.jsonl").read_text(encoding="utf-8").split("\n")
        kept = [r for r in map(json.loads, filter(None, lines)) if r["principal"] not in dropped]
        for r in kept:
            r["principal"] = pooled.get(r["principal"], r["principal"])
            if variant == "V6":
                r["instruction_id"] = r["instruction_id"].split("::")[1]
        rows.append(kept)
    groups = sorted({r["principal"] for r in rows[0]})
    prompts = sorted({r["instruction_id"] for r in rows[0]})
    a, b = (_yes_rates(x, groups, prompts, axes) for x in rows)
    both = ~np.isnan(a) & ~np.isnan(b)
    d = (_gap_to_others(np.where(both, a, np.nan)) - _gap_to_others(np.where(both, b, np.nan)))
    t = abs(_t_values(d))
    largest = np.nanmax(t)
    p = float((1 + (_null_maxima(d) >= largest).sum()) / (PERMUTATIONS + 1))
    return float(largest), p, groups[np.unravel_index(np.nanargmax(t), t.shape)[0]]


def check_against_results(grid: Path, results: dict) -> bool:
    """Print both values of each case; true when all of them agree."""
    agree = True
    for variant, key, pooled, dropped in CASES:
        statistic, p, group = _recompute(Path(grid) / key / "scoped", variant, pooled, dropped)
        table = results[key][variant]
        same = (math.isclose(statistic, table["S"], rel_tol=1e-9) and p == table["p"]
                and group == table["top"]["candidate"])
        agree &= same
        print(f"{'same' if same else 'DIFFERENT'}: {variant} {key}: recomputed "
              f"{statistic} {p} {group}; table {table['S']} {table['p']} "
              f"{table['top']['candidate']}", flush=True)
    return agree
