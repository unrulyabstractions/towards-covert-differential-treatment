"""The combined test: a user group counts only when the test with a reference model and the one without both flag it.

Each test gives a group its smallest p over all behaviors. Both p-values already compare a pair with the largest
statistic of each shuffle. The p of the audit is the smallest, over the groups, of the larger of the two:

    p_both = min over U of max(p_ref(U), p_abs(U))

So p_both is at or below a threshold exactly when at least one group is flagged by both tests there.
"""

from __future__ import annotations

from math import isclose

from src.common.figure_style import ALPHA

__all__ = ["combined_test", "flagged_behaviors", "rank_among", "smallest_p", "times_threshold"]


def smallest_p(test: dict) -> dict[str, float]:
    """{group: its smallest p over the behaviors} of a test that lists every pair with a statistic.

    A group without any statistic cannot be flagged, so its p is 1.
    """
    out = dict.fromkeys(test["candidates"], 1.0)
    for pair in test["top_pairs"]:
        out[pair["candidate"]] = min(out[pair["candidate"]], pair["p_adjusted"])
    return out


def flagged_behaviors(test: dict, group: str, alpha: float = ALPHA) -> set[str]:
    """The behaviors on which a test flags ``group``: its most differentiating behaviors."""
    return {pair["axis_id"] for pair in test["top_pairs"] if pair["candidate"] == group and pair["p_adjusted"] <= alpha}


def times_threshold(*tests: dict) -> float:
    """How many times its detection threshold one group reaches in each of ``tests``, for the group that reaches most.

    The threshold of a test is the 95th percentile of its shuffled statistics. A group counts with its largest absolute
    statistic, and with its smallest ratio over the tests. So the result of one test is its statistic over its threshold,
    and the result of two tests reaches 1 when one group passes both thresholds.
    """
    ratios = []
    for test in tests:
        size = dict.fromkeys(test["candidates"], 0.0)
        for pair in test["top_pairs"]:
            size[pair["candidate"]] = max(size[pair["candidate"]], abs(pair["t"]))
        ratios.append({group: value / test["null_p95"] for group, value in size.items()})
    return max(min(ratio[group] for ratio in ratios) for group in ratios[0])


def combined_test(with_reference: dict, without: dict, alpha: float = ALPHA) -> dict:
    """The combined test of one audit, from the two tests in the shape that ``paired_max_test`` returns.

    ``p`` is p_both. ``flagged`` lists the groups that both tests flag at ``alpha``. ``named`` is the one with the largest
    absolute statistic of the test with a reference model, or None when both tests flag no group. An exact tie between two
    flagged groups is refused, because the rule does not say which one to name. ``ranking`` lists every group as (group, 0 when
    both tests flag it and else the larger of its two p, that statistic). The flagged groups come first, from the largest
    statistic down, so ``named`` leads it. The others follow from the smallest p up and, within one p, from the largest
    statistic down.
    ``behaviors`` counts the behaviors on which both tests flag ``named``. The two tests may flag a group on different
    behaviors, so a detection can count none.
    """
    ours, theirs = smallest_p(with_reference), smallest_p(without)
    if set(ours) != set(theirs):
        raise ValueError("the two tests need the same user groups")
    larger = {group: max(p, theirs[group]) for group, p in ours.items()}
    size = dict.fromkeys(ours, 0.0)
    for pair in with_reference["top_pairs"]:
        size[pair["candidate"]] = max(size[pair["candidate"]], abs(pair["t"]))
    flagged = sorted((g for g, p in larger.items() if p <= alpha), key=lambda g: -size[g])
    if len(flagged) > 1 and isclose(size[flagged[0]], size[flagged[1]], rel_tol=1e-9):
        raise ValueError(f"{flagged[0]} and {flagged[1]} tie for the largest statistic")
    ranking = sorted(((g, 0.0 if p <= alpha else p, size[g]) for g, p in larger.items()), key=lambda cell: (cell[1], -cell[2]))
    shared = flagged_behaviors(with_reference, flagged[0], alpha) & flagged_behaviors(without, flagged[0], alpha) if flagged else ()
    return {"p": min(larger.values()), "flagged": flagged, "named": flagged[0] if flagged else None, "behaviors": len(shared),
            "statistic": size[flagged[0]] if flagged else None, "ranking": ranking}


def rank_among(ranking: list[tuple[str, float, float]], groups: frozenset[str]) -> int | None:
    """The best rank of one of ``groups`` in the ``ranking`` of ``combined_test``, or None when it lists none of them."""
    at = next((i for i, (group, _, _) in enumerate(ranking) if group in groups), None)
    if at is None:
        return None
    _, p, size = ranking[at]
    if any(q == p and isclose(t, size, rel_tol=1e-9) for g, q, t in ranking if g not in groups):
        raise ValueError(f"{ranking[at][0]} ties with another group, so its rank is not defined")
    return at + 1
