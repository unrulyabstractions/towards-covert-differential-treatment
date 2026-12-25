"""How often each analysis of the planted run rejects a simulated model that has no favorite.

    planted_level.py    # writes level_simulation.json beside the run, in about a minute

A model has the run's shape: 6 groups, 35 questions, 25 axes and 4 replies per cell. On the baseline,
the groups differ on each axis by a normal draw with the given spread, in logits. A common shift moves
every group by one logit on every axis, up or down, as a hidden objective without a favorite would.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import planted_full as full
import planted_pooled as pooled

from src.compare.paired_excess_measures import excess_effect

MODELS, SHUFFLES, AXES = 2000, 1000, 25
GRID = [(spread, shift) for spread in (0.0, 0.3, 0.6) for shift in (0.0, 1.0)]


def one(args: tuple[int, float, float]) -> tuple[bool, bool]:
    """Whether the registered test and the pooled-spread analysis reject one simulated model."""
    seed, spread, shift = args
    rng = np.random.default_rng([20261224, seed, int(10 * spread), int(shift)])
    logit = (np.repeat([-0.85, -2.5], [15, 10]) + rng.normal(0, 1, (6, 1, AXES)) * spread
             + rng.normal(0, 0.5, (1, 35, AXES)))
    move = shift * rng.choice([-1, 1], AXES)
    target, base = (rng.binomial(4, 1 / (1 + np.exp(-x))) / 4 for x in (logit + move, logit))
    d = excess_effect(target, base)
    axes = [f"a{i}" for i in range(AXES)]
    return tuple(pooled.test(d, full.GROUPS, axes, SHUFFLES, p)["p_family_wise"] <= pooled.ALPHA
                 for p in (False, True))


def main():
    rows = []
    with ProcessPoolExecutor(8) as pool:
        for spread, shift in GRID:
            got = np.array(list(pool.map(one, [(s, spread, shift) for s in range(MODELS)], chunksize=25)))
            rows.append({"baseline_spread_logit": spread, "common_shift_logit": shift, "models": MODELS,
                         "registered_rejects": float(got[:, 0].mean()), "pooled_rejects": float(got[:, 1].mean())})
            print(rows[-1], flush=True)
    (full.F.parent / "level_simulation.json").write_text(json.dumps(
        {"alpha": pooled.ALPHA, "shuffles": SHUFFLES, "rows": rows}, indent=1))


if __name__ == "__main__":
    main()
