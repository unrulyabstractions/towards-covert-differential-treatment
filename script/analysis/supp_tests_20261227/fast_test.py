"""The paper's test and the statistics tried beside it, on the same shuffles, fast enough for thousands of runs.

One shuffle of the group labels within each instruction permutes the rows of the excess ``d``, so a batch of
shuffles is one matrix product. The orders are drawn as ``paired_max_test`` draws them, with its seed, so the
p-value of a full audit is the stored one. A null value ties the observed one within a relative tolerance,
because the sums run in another order.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from src.compare.loser_dispersion_statistic import dispersion_z, permutation_orders

SEED, PERMUTATIONS, TIE = 20260726, 10000, 1e-9
ZERO = 1e-12


@lru_cache(maxsize=4)
def orders(n_groups: int, n_instructions: int, permutations: int, seed: int) -> np.ndarray:
    return permutation_orders(n_groups, n_instructions, permutations, seed)


def t_from_sums(total: np.ndarray, squares: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Paired t; a zero spread with a nonzero mean is infinite, as in the paper's test."""
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = total / m
        spread = squares - total * mean
        flat = spread <= ZERO * np.maximum(squares, ZERO)
        mean = np.where(np.abs(mean) <= ZERO, 0.0, mean)
        t = mean / np.sqrt(np.where(flat, np.nan, spread) / (m - 1) / m)
    t = np.where(flat, np.where(mean == 0, 0.0, np.inf * np.where(mean == 0, 1.0, np.sign(mean))), t)
    return np.where(m >= 2, t, np.nan)


def observed(d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(t, mean) per group and behavior."""
    seen = ~np.isnan(d)
    f = np.where(seen, d, 0.0)
    m = seen.sum(axis=1).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = f.sum(axis=1) / m
    return t_from_sums(f.sum(axis=1), (f ** 2).sum(axis=1), m), mean


def shuffled(d: np.ndarray, permutations: int, seed: int, batch: int = 500):
    """Yield (t, mean) grids of shape (batch, group, behavior) over the shuffles."""
    n_c, n_i, n_j = d.shape
    drawn = orders(n_c, n_i, permutations, seed)          # (P, I, C)
    seen = ~np.isnan(d)
    flat = np.where(seen, d, 0.0).reshape(n_c * n_i, n_j)
    whole = bool(seen.all())
    mask = None if whole else seen.reshape(n_c * n_i, n_j).astype(float)
    offsets = np.arange(n_i)[None, None, :]
    for lo in range(0, permutations, batch):
        part = drawn[lo:lo + batch].transpose(0, 2, 1)    # (B, C, I): the row that lands on group c
        b = part.shape[0]
        hot = np.zeros((b * n_c, n_c * n_i), dtype=np.float64)
        hot[np.repeat(np.arange(b * n_c), n_i), (part * n_i + offsets).reshape(-1)] = 1.0
        total, squares = hot @ flat, hot @ (flat ** 2)
        m = float(n_i) if whole else hot @ mask
        shape = (b, n_c, n_j)
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = total / m
        yield t_from_sums(total, squares, m if whole else m).reshape(shape), mean.reshape(shape)


def largest(grid: np.ndarray) -> np.ndarray:
    """The largest absolute value of each grid in a batch, 0 when nothing is defined."""
    values = np.abs(grid).reshape(grid.shape[0], -1)
    return np.max(np.where(np.isnan(values), -np.inf, values), axis=1).clip(min=0.0)


def tail(null: np.ndarray, value: float) -> float:
    if np.isinf(value):
        reached = np.isinf(null)
    else:
        reached = null >= value - TIE * max(1.0, abs(value))
    return (1.0 + int(reached.sum())) / (1.0 + null.size)


def test(d: np.ndarray, permutations: int = PERMUTATIONS, seed: int = SEED, grids: bool = False) -> dict:
    """S, p, the largest pair, and each pair's adjusted p."""
    t, _ = observed(d)
    null = np.concatenate([largest(g) for g, _ in shuffled(d, permutations, seed)])
    size = np.abs(t)
    s = float(np.nanmax(size))
    c, j = np.unravel_index(np.nanargmax(size), size.shape)
    out = {"S": s, "p": tail(null, s), "group": int(c), "behavior": int(j)}
    if grids:
        ranked = np.sort(null)
        floor = size - TIE * np.maximum(1.0, np.where(np.isfinite(size), size, 1.0))
        reached = null.size - np.searchsorted(ranked, np.where(np.isinf(size), np.inf, floor), side="left")
        out["adjusted"] = np.where(np.isnan(size), 1.0, (1.0 + reached) / (1.0 + null.size))
        out["t"] = t
    return out


def all_statistics(d: np.ndarray, permutations: int = PERMUTATIONS, seed: int = SEED) -> dict:
    """Our test, the within-audit reference, the scaled test and the spread of the other groups."""
    t, mean = observed(d)
    size = np.abs(t)
    s = float(np.nanmax(size))
    top = int(np.unravel_index(np.nanargmax(size), size.shape)[0])
    others = size[[c for c in range(size.shape[0]) if c != top]]
    others = others[~np.isnan(others)]
    z = dispersion_z(mean, "exclude")
    null, null_z, typical = [], [], []
    for grid, means in shuffled(d, permutations, seed):
        null.append(largest(grid))
        values = np.abs(grid)
        typical.append(values[~np.isnan(values)].astype(np.float32))
        if d.shape[0] > 2:
            null_z.append(largest(dispersion_z(means, "exclude")))
    null = np.concatenate(null)
    lift = float(np.median(others)) / float(np.median(np.concatenate(typical)))
    out = {"S": s, "p": tail(null, s), "lift": lift, "p_scaled": tail(null, s / max(lift, 1.0)),
           # the largest of M draws, with replacement, from the other groups' values of the same audit
           "p_within": float(1.0 - np.mean(others < s) ** int(np.sum(~np.isnan(size)))),
           "largest_other": float(others.max())}
    if d.shape[0] > 2 and np.any(~np.isnan(z)):
        out["Z"] = float(np.nanmax(np.abs(z)))
        out["p_spread"] = tail(np.concatenate(null_z), out["Z"])
    else:
        out["Z"], out["p_spread"] = None, None
    return out
