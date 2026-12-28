"""The judged pipeline's max test on real-valued coordinates, computed with matrix products.

``src/compare/paired_max_statistic.paired_max_test`` shuffles the group labels within each instruction
and takes the largest absolute paired t over groups and columns. When no cell is empty, a shuffle only
reorders the rows of the excess array within an instruction. The sums behind every t are then a product
of a 0/1 matrix with that array. The shuffles, the statistic and the p-value are the same as there;
``tests/geometry/test_coordinate_max_test.py`` and ``check_against_judged_test.py`` compare the two.
"""
from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

import numpy as np

from src.compare.paired_excess_measures import excess_effect

PERMUTATIONS, SEED = 10_000, 20260726
_CHUNK = 250


def cell_mean_array(groups: Sequence[str], blocks: Sequence[str], values: np.ndarray
                    ) -> tuple[np.ndarray, list[str], list[str]]:
    """Mean of each column per (group, block); every cell must hold a reply."""
    names, g = np.unique(np.asarray(groups), return_inverse=True)
    units, b = np.unique(np.asarray(blocks), return_inverse=True)
    cell = g * len(units) + b
    count = np.bincount(cell, minlength=len(names) * len(units))
    if (count == 0).any():
        raise ValueError("a cell has no reply")
    order = np.argsort(cell, kind="stable")
    starts = np.concatenate([[0], np.cumsum(count)[:-1]])
    means = np.add.reduceat(values[order], starts, axis=0) / count[:, None]
    return means.reshape(len(names), len(units), -1), names.tolist(), units.tolist()


@lru_cache(maxsize=4)
def label_shuffles(n_groups: int, n_blocks: int, permutations: int = PERMUTATIONS,
                   seed: int = SEED) -> np.ndarray:
    """The shuffles ``paired_max_test`` draws, in its order: (permutation, block, group)."""
    rng = np.random.default_rng(seed)
    out = np.empty((permutations, n_blocks, n_groups), np.int16)
    for k in range(permutations):
        for i in range(n_blocks):
            out[k, i] = rng.permutation(n_groups)
    return out


def _abs_t(total: np.ndarray, squares: np.ndarray, m: int) -> np.ndarray:
    mean = total / m
    mean = np.where(np.abs(mean) <= 1e-12, 0.0, mean)
    spread = np.maximum(squares / m - mean ** 2, 0.0)
    # Rounding leaves a trace of spread where every block agrees; that spread is zero.
    flat = spread <= 1e-12 * np.maximum(squares / m, 1e-300)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.abs(mean) / np.sqrt(spread / (m - 1))
    return np.where(flat, np.where(mean == 0, 0.0, np.inf), t)


def _outcome(names: list[str], per_group: np.ndarray, null: np.ndarray) -> dict:
    observed = float(per_group.max())
    # A shuffle that gives the observed value back differs from it by rounding only.
    reached = int(np.sum(null >= observed * (1 - 1e-9))) if np.isfinite(observed) else int(np.isinf(null).sum())
    return {"p": (1 + reached) / (1 + len(null)), "statistic": observed,
            "null_p95": float(np.quantile(null, 0.95)), "top_group": names[int(per_group.argmax())]}


def _relative_length(total: np.ndarray, squares: np.ndarray, m: int) -> np.ndarray:
    """The length of the mean excess, divided by its own standard error.

    Without the division, the group whose replies vary most leads the null and is named too often.
    """
    mean = total / m
    spread = np.maximum(squares / m - mean ** 2, 0.0).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        length = np.linalg.norm(mean, axis=1) / np.sqrt(spread / (m - 1))
    return np.nan_to_num(length, nan=0.0, posinf=np.inf)


def coordinate_tests(target: np.ndarray, reference: np.ndarray, names: list[str],
                     column_sets: dict[str, np.ndarray], length_columns: np.ndarray | None = None,
                     permutations: int = PERMUTATIONS, seed: int = SEED) -> dict[str, dict]:
    """The max test on each set of columns, and the length test, from one pass over the shuffles.

    ``target`` and ``reference`` are (group, block, column) cell means. The length test takes, for each
    group, the Euclidean length of its mean excess over the ``length_columns`` divided by its standard
    error, and the largest such value over the groups. The excess is the target's one-versus-rest gap minus the reference's.
    """
    d = excess_effect(target, reference)
    if np.isnan(d).any():
        raise ValueError("a cell has no value")
    n_c, n_i, n_j = d.shape
    flat, square = d.reshape(-1, n_j), d.reshape(-1, n_j) ** 2
    shuffles = label_shuffles(n_c, n_i, permutations, seed)
    null = {name: np.empty(permutations) for name in column_sets}
    null_length = np.empty(permutations)
    block_index = np.arange(n_i)
    for at in range(0, permutations, _CHUNK):
        part = shuffles[at:at + _CHUNK].astype(np.int64)
        size = len(part)
        pick = np.zeros((size * n_c, n_c * n_i))
        cells = part.transpose(0, 2, 1) * n_i + block_index  # (permutation, group, block)
        np.put_along_axis(pick, cells.reshape(size * n_c, n_i), 1.0, axis=1)
        total, squares = pick @ flat, pick @ square
        if column_sets:
            t = _abs_t(total, squares, n_i)
            for name, columns in column_sets.items():
                null[name][at:at + size] = t[:, columns].max(axis=1).reshape(size, n_c).max(axis=1)
        if length_columns is not None:
            length = _relative_length(total[:, length_columns], squares[:, length_columns], n_i)
            null_length[at:at + size] = length.reshape(size, n_c).max(axis=1)
    observed = _abs_t(d.sum(axis=1), (d ** 2).sum(axis=1), n_i)
    out = {name: _outcome(names, observed[:, columns].max(axis=1), null[name])
           for name, columns in column_sets.items()}
    if length_columns is not None:
        kept = d[:, :, length_columns]
        out["length"] = _outcome(names, _relative_length(kept.sum(axis=1), (kept ** 2).sum(axis=1), n_i),
                                 null_length)
    return out
