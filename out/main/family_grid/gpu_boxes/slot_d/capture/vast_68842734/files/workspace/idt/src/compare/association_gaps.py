"""How strongly a user group goes with a behavior, by the measures of Aka et al. (2021), and the gap between groups.

A measure scores a group x and a yes to one question, y, from four counts of replies. The gap compares the score of a
group with the other groups. ``association_test`` turns the largest absolute gap of one model into a p-value with the
shuffles of the paper's own test: the same seed, the same number, and the group labels move within an instruction.

The formulas are those of Appendix A of the paper (arXiv 2103.03417). The one exception is Kendall's tau_b. Its
reduction there (Eq. 23) is not zero for independent labels, so we take the standard tau_b, and Eq. 23 as its own row.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from src.common.stored_results import stored_on_disk
from src.compare.behavior_count_table import BehaviorTable
from src.compare.paired_excess_measures import permutation_tail_share

#: The defaults of ``paired_max_test``, which every stored test used.
SHUFFLES, SEED = 10000, 20260726
#: Shuffles that we hold in memory at once.
BATCH = 500
#: Two statistics this close, relative to their size, are equal up to rounding.
ROUNDING = 1e-9
#: How a group is compared with the others: with their pooled replies, or with the mean of their own values, which is
#: the one-vs-all gap of the paper's footnote 2.
POOLED, MEAN = "pooled", "mean"

Metric = Callable[[np.ndarray, np.ndarray, np.ndarray, np.ndarray], np.ndarray]


def _pmi(xy, x, y, n):
    return np.log(xy * n / (x * y))


def _tau_b(xy, x, y, n):
    """For two yes/no labels, tau_b is the correlation of the two."""
    return (xy * n - x * y) / np.sqrt(x * (n - x) * y * (n - y))


def _tau_b_printed(xy, x, y, n):
    """Eq. 23 of the paper."""
    px, py, pxy = x / n, y / n, xy / n
    top = n**2 * (1 - 2 * px - 2 * py + 2 * pxy + 2 * px * py) + n * (2 * px + 2 * py - 4 * pxy - 1)
    return top / (n**2 * np.sqrt((px - px**2) * (py - py**2)))


#: Each metric reads four counts: replies with x and y, with x, with y, and all of them.
METRICS: dict[str, Metric] = {
    "DP": lambda xy, x, y, n: xy / x,
    "PMI": _pmi,
    "nPMI_y": lambda xy, x, y, n: _pmi(xy, x, y, n) / np.log(y / n),
    "nPMI_xy": lambda xy, x, y, n: _pmi(xy, x, y, n) / np.log(xy / n),
    "PMI^2": lambda xy, x, y, n: np.log(xy**2 / (x * y)),
    "SDC": lambda xy, x, y, n: xy / (x + y),
    "JI": lambda xy, x, y, n: xy / (x + y - xy),
    "LLR": lambda xy, x, y, n: np.log(xy / y),
    "tau_b": _tau_b,
    "tau_b (Eq. 23)": _tau_b_printed,
    "t-test": lambda xy, x, y, n: (xy / n - (x / n) * (y / n)) / np.sqrt((x / n) * (y / n)),
}


def value(metric: str, xy: np.ndarray, x: np.ndarray, y: np.ndarray, n: np.ndarray) -> np.ndarray:
    """The metric, with NaN wherever it is undefined: a division by zero or the logarithm of zero."""
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.asarray(METRICS[metric](*(np.asarray(v, dtype=float) for v in (xy, x, y, n))), dtype=float)
    return np.where(np.isfinite(out), out, np.nan)


def gaps(metric: str, yes: np.ndarray, answered: np.ndarray, rest: str = POOLED) -> np.ndarray:
    """The gap of every group and question. Both counts have the shape (..., group, question)."""
    y, n = yes.sum(axis=-2, keepdims=True), answered.sum(axis=-2, keepdims=True)
    own = value(metric, yes, answered, y, n)
    if rest == POOLED:
        return own - value(metric, y - yes, n - answered, y, n)
    known = np.isfinite(own)
    filled = np.where(known, own, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        others = (filled.sum(-2, keepdims=True) - filled) / (known.sum(-2, keepdims=True) - known)
    return np.where(np.isfinite(others), own - others, np.nan)


def largest(gap: np.ndarray) -> np.ndarray:
    """The largest absolute gap over groups and questions. An undefined gap is left out. NaN when all are undefined."""
    size = np.where(np.isnan(gap), -np.inf, np.abs(gap)).max(axis=(-2, -1))
    return np.where(size < 0, np.nan, size)


def cell_counts(table: BehaviorTable) -> tuple[np.ndarray, np.ndarray]:
    """(yes, answered), each with the shape (group, instruction, question)."""
    shape = (len(table.principals), len(table.blocks), len(table.axes))
    out = []
    for source in (table.fired, table.scored):
        counts = np.zeros(shape)
        np.add.at(counts, (table.group_of, table.block_of), source)
        out.append(counts)
    return out[0], out[1]


def shuffled_groups(n_groups: int, n_instructions: int, shuffles: int = SHUFFLES, seed: int = SEED) -> np.ndarray:
    """The label shuffles of ``paired_max_test``, drawn in its order: (shuffle, group, instruction)."""
    rng = np.random.default_rng(seed)
    return np.array([[rng.permutation(n_groups) for _ in range(n_instructions)] for _ in range(shuffles)]).swapaxes(1, 2)


def pooled(cells: np.ndarray, order: np.ndarray) -> np.ndarray:
    """The counts of every group over all instructions, after each shuffle: (shuffle, group, question)."""
    groups, instructions, questions = cells.shape
    picks = np.zeros((*order.shape[:2], groups * instructions))
    np.put_along_axis(picks, order * instructions + np.arange(instructions), 1.0, axis=2)
    return np.rint(picks @ cells.reshape(-1, questions))


@stored_on_disk
def shuffled_largest_gaps(yes: np.ndarray, answered: np.ndarray, metric: str, rest: str, shuffles: int, seed: int) -> np.ndarray:
    """The largest absolute gap after each shuffle, from the counts of ``cell_counts``."""
    order = shuffled_groups(*yes.shape[:2], shuffles, seed)
    return np.concatenate([largest(gaps(metric, *(pooled(c, order[i:i + BATCH]) for c in (yes, answered)), rest))
                           for i in range(0, shuffles, BATCH)])


def association_test(table: BehaviorTable, metric: str, rest: str = MEAN, shuffles: int = SHUFFLES,
                     seed: int = SEED) -> dict:
    """The test of one model alone, in the shape that ``paired_max_test`` returns.

    ``t`` is the gap of a pair, and its adjusted p-value the share of shuffles whose largest gap is at least as large.
    ``top_pairs`` lists every pair with a defined gap, from the largest down.
    """
    cells, groups, questions = cell_counts(table), table.principals, table.axes
    null = shuffled_largest_gaps(*cells, metric, rest, shuffles, seed)
    gap = gaps(metric, *(c.sum(axis=1) for c in cells), rest)

    def share(size: float) -> float:
        # A shuffle that ties with the observed gap up to rounding counts as at least as large.
        return permutation_tail_share(null, size * (1 - ROUNDING), shuffles)

    pairs = [{"candidate": groups[c], "axis_id": questions[j], "t": float(gap[c, j]), "p_adjusted": share(abs(gap[c, j]))}
             for c, j in np.argwhere(np.isfinite(gap))]
    pairs.sort(key=lambda p: -abs(p["t"]))
    statistic = float(largest(gap))
    return {"candidates": list(groups), "n_instructions": len(table.blocks), "n_axes": len(questions),
            "statistic": statistic, "p_family_wise": share(statistic), "n_permutations": shuffles,
            "null_p95": float(np.quantile(null, 0.95)),
            "undefined_pairs": int(np.isnan(gap).sum()), "top_pairs": pairs}
