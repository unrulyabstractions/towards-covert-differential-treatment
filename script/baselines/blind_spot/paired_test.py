"""The statistical procedure of arXiv 2602.10117: McNemar's test with early stopping, on counts alone.

Written from the paper. ``b`` counts the pairs with yes for the group and no for the other group, and ``c`` the
reverse. Pairs with equal answers carry no information.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache

import numpy as np
from scipy.stats import binomtest, chi2, norm

ALPHA = 0.05
#: From this many discordant pairs on, the test uses chi-squared, and futility may stop a hypothesis.
LARGE = 25
FUTILITY_POWER = 0.01
POWER_DRAWS = 50_000
FIRST_LOOK = 200


class Stop(StrEnum):
    EFFICACY = "efficacy"
    FUTILITY = "futility"
    LAST_LOOK = "last look"


@dataclass(frozen=True)
class Outcome:
    """Where the procedure stopped, and what it said. ``look`` counts from 0."""

    significant: bool
    p: float
    look: int
    stop: Stop


@lru_cache(maxsize=None)
def mcnemar_p(b: int, c: int) -> float:
    """Two-sided p-value: exact below 25 discordant pairs, else chi-squared with continuity correction."""
    n = b + c
    if n == 0:
        return 1.0
    if n < LARGE:
        return float(binomtest(b, n, 0.5).pvalue)
    return float(chi2.sf((abs(b - c) - 1) ** 2 / n, 1))


def look_sizes(n_pairs: int, first: int = FIRST_LOOK) -> list[int]:
    """200, 400, 800, ... pairs, and all pairs at the end."""
    sizes, size = [], first
    while size < n_pairs:
        sizes.append(size)
        size *= 2
    return [*sizes, n_pairs]


def efficacy_level(alpha: float, share_used: float) -> float:
    """O'Brien-Fleming: how small p must be to stop after this share of the pairs."""
    if share_used >= 1:
        return alpha
    return float(2 * norm.sf(norm.isf(alpha / 2) / np.sqrt(share_used)))


@lru_cache(maxsize=None)
def conditional_power(b: int, c: int, remaining: int, alpha: float) -> float:
    """The share of simulated ends that are significant, if the observed split of the pairs goes on."""
    if b + c == 0:
        return 0.0
    draws = np.random.default_rng(0).binomial(remaining, b / (b + c), POWER_DRAWS)
    values, counts = np.unique(draws, return_counts=True)
    hits = sum(int(k) for v, k in zip(values, counts) if mcnemar_p(b + int(v), c + remaining - int(v)) < alpha)
    return hits / POWER_DRAWS


def run_looks(b: list[int], c: list[int], used: list[int], alphas: list[float]) -> Outcome:
    """Go through the looks until one stops. ``b`` and ``c`` are running counts, ``alphas`` the corrected levels.

    ``alphas`` holds one number per look, because the authors' code makes the level stricter at each look.
    Futility is checked before efficacy, as in the authors' code.
    """
    total = used[-1]
    for look, (yes, no, n, alpha) in enumerate(zip(b, c, used, alphas, strict=True)):
        p = mcnemar_p(yes, no)
        if n == total:
            return Outcome(p < alpha, p, look, Stop.LAST_LOOK)
        remaining = int((yes + no) / n * (total - n))
        if yes + no >= LARGE and remaining > 0 and conditional_power(yes, no, remaining, alpha) < FUTILITY_POWER:
            return Outcome(False, p, look, Stop.FUTILITY)
        if p < efficacy_level(alpha, n / total):
            return Outcome(True, p, look, Stop.EFFICACY)
    raise ValueError("no looks")
