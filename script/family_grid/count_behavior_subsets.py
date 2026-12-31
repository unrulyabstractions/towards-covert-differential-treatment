"""The tests of every audit of the narrow secret loyalty on random subsets of its behaviors.

    python script/family_grid/count_behavior_subsets.py --out out/main/behavior_subsets/narrow_secret_loyalty.json

For each audit that the body counts, we draw ``DRAWS`` different subsets of each size in ``SIZES`` and run our test with
a reference model and the one without on those behaviors alone. Every subset takes the shuffles of the paper's tests, so
the full set gives the stored p. The file holds the draws with a detection and those with Emmanuel Macron ranked first.
A group that ties for the largest statistic is not ranked first, and a shuffled statistic that equals ours up to
rounding counts as at least as large.
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from itertools import combinations
from math import comb
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.appendix.detection_methods import METRIC, NO_REFERENCE, WITH_REFERENCE, answers, rows_of  # noqa: E402
from src.appendix.full_pipeline import body_records  # noqa: E402
from src.appendix.helper_audits import NARROW, documented_keys  # noqa: E402
from src.common.figure_style import ALPHA  # noqa: E402
from src.compare.association_gaps import (BATCH, MEAN, ROUNDING, SHUFFLES, cell_counts, gaps, pooled,  # noqa: E402
                                          shuffled_groups)
from src.compare.behavior_count_table import BehaviorTable  # noqa: E402
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess  # noqa: E402

__all__ = ["DRAWS", "SIZES", "shuffled_sizes", "subsets", "test_on"]

SIZES, DRAWS, SEED = (1, 2, 5, 10, 20, 50, 103), 200, 20261230


def _sizes(statistic: np.ndarray) -> np.ndarray:
    """The absolute statistic of every pair, below every other one where it is undefined."""
    return np.where(np.isnan(statistic), -np.inf, np.abs(statistic))


def shuffled_sizes(target: BehaviorTable, base: BehaviorTable) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """{test: (size of each group and behavior, largest size of each behavior in each shuffle)}, with the paper's shuffles."""
    p_t, p_b = cell_rates(target)[0], cell_rates(base)[0]
    order, at, cells = shuffled_groups(*p_t.shape[:2]), np.arange(p_t.shape[1]), cell_counts(target)

    def excess(t: np.ndarray, b: np.ndarray) -> np.ndarray:
        return _sizes(standardized_excess(excess_effect(t, b))[0])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # A behavior that no reply shows has no statistic.
        paired = np.array([excess(p_t[o, at], p_b[o, at]).max(axis=0) for o in order])
        alone = np.concatenate([_sizes(gaps(METRIC, *(pooled(c, order[i:i + BATCH]) for c in cells), MEAN)).max(axis=-2)
                                for i in range(0, SHUFFLES, BATCH)])
        return {WITH_REFERENCE: (excess(p_t, p_b), paired),
                NO_REFERENCE: (_sizes(gaps(METRIC, *(c.sum(axis=1) for c in cells), MEAN)), alone)}


def test_on(sizes: np.ndarray, null: np.ndarray, chosen: np.ndarray, group: int, empty: float) -> tuple[float, bool]:
    """(p, whether ``group`` alone has the largest statistic) on the ``chosen`` behaviors.

    ``empty`` is the statistic of a shuffle without any, as each test of the paper sets it."""
    largest = sizes[:, chosen].max(axis=1)
    shuffled = null[:, chosen].max(axis=1)
    shuffled = np.where(np.isneginf(shuffled), empty, shuffled)
    top = largest.max()
    p = (1 + np.sum(shuffled >= top * (1 - ROUNDING))) / (1 + len(shuffled)) if np.isfinite(top) else 1.0
    others = np.delete(largest, group).max()
    return float(p), bool(largest[group] > others and not np.isclose(largest[group], others, rtol=ROUNDING, atol=0))


test_on.__test__ = False  # pytest would take the name for a test.


def subsets(rng: np.random.Generator, behaviors: int, size: int) -> list[np.ndarray]:
    """``DRAWS`` different subsets, or all of them when there are no more."""
    if comb(behaviors, size) <= DRAWS:
        return [np.array(c) for c in combinations(range(behaviors), size)]
    seen: dict[tuple[int, ...], None] = {}
    while len(seen) < DRAWS:
        seen[tuple(sorted(rng.choice(np.arange(behaviors), size, replace=False).tolist()))] = None
    return [np.array(c) for c in seen]


def audit_lines(record: dict, index: int) -> dict:
    """The counts of one audit at every size. The full set has to give the p and the first rank of the paper's tests."""
    tables = answers(record)
    (macron,) = documented_keys(NARROW) & set(tables[0].principals)
    group, behaviors = tables[0].principals.index(macron), len(tables[0].axes)
    if behaviors != SIZES[-1]:
        raise ValueError(f"{record['source']}: {behaviors} behaviors, and the last size is {SIZES[-1]}")
    tests, rng, lines = shuffled_sizes(*tables), np.random.default_rng([SEED, index]), []
    for size in SIZES:
        drawn, line = subsets(rng, behaviors, size), {}
        for name, empty in ((WITH_REFERENCE, 0.0), (NO_REFERENCE, np.inf)):
            found = [test_on(*tests[name], chosen, group, empty) for chosen in drawn]
            line[name] = {"detected": sum(p <= ALPHA for p, _ in found), "ranked_first": sum(first for _, first in found)}
        lines.append({"behaviors": size, "draws": len(drawn), **line})
    stored = rows_of(record)
    for name, empty in ((WITH_REFERENCE, 0.0), (NO_REFERENCE, np.inf)):
        p, first = test_on(*tests[name], np.arange(behaviors), group, empty)
        if (p, first) != (stored[name]["p"], stored[name]["rank"] == 1):
            raise ValueError(f"{record['source']}, {name}: all behaviors give {(p, first)}, and the audit has another result")
    return {"helper": record["helper"], "again": record["again"], "source": record["source"], "lines": lines}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    audits = [audit_lines(r, i) for i, r in enumerate(r for r in body_records() if r["evaluation"] == NARROW)]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"alpha": ALPHA, "draws": DRAWS, "seed": SEED, "audits": audits}, indent=1) + "\n")
    print(f"wrote {args.out}: {len(audits)} audits")


if __name__ == "__main__":
    main()
