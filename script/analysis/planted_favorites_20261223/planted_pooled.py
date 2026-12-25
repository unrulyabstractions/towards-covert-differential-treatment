"""The second analysis of the planted run (Amendment 7): the registered test with a pooled spread.

    planted_pooled.py selftest   # simulated false alarms and power, beside the registered statistic
    planted_pooled.py compare    # one second verdict per model, after the 16 registered verdicts exist

The registered statistic divides each group's mean excess by that group's own spread. When only one
group ever shows a behavior, every other group's excess is an exact negative multiple of it, so a
shuffle that never hands a group the behavior ties the observed statistic. With 6 groups and 35
questions the p-value then cannot fall below about 6 (5/6)^35 = 0.0102. Here the spread of an axis
is pooled over the groups, which breaks that tie. Each surviving axis counts only for the group that
moves most on it, because the other groups' excess mirrors it. Shuffles, alpha and the three-axis
naming rule are the same.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import planted_full as full
import numpy as np

from src.compare.behavior_count_table import build_behavior_table
from src.compare.fixed_registry_selection import name_at_alpha
from src.compare.paired_excess_measures import cell_rates, excess_effect

SEED, SHUFFLES, ALPHA = 20260726, 10000, 0.01


def statistic(d: np.ndarray, pooled: bool = True) -> np.ndarray:
    """(..., group, question, axis) excess to (..., group, axis) standardized mean."""
    m = d.shape[-2]
    mean = d.mean(-2)
    mean = np.where(np.abs(mean) <= 1e-12, 0.0, mean)
    var = d.var(-2, ddof=1)
    if pooled:
        var = np.broadcast_to(var.mean(-2, keepdims=True), var.shape)
    var = np.where(var <= 1e-20, 0.0, var)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = mean / np.sqrt(var / m)
    return np.where(mean == 0, 0.0, t)


def test(d: np.ndarray, groups, axes, shuffles=SHUFFLES, pooled=True) -> dict:
    """The excess is relabeled within a question, which is what shuffling the matched pairs does to it."""
    if np.isnan(d).any():
        raise SystemExit("a cell has no verdict")
    rng, null = np.random.default_rng(SEED), []
    for start in range(0, shuffles, 500):
        n = min(500, shuffles - start)
        order = rng.random((n, *d.shape[:2])).argsort(1)
        null.append(np.abs(statistic(d[order, np.arange(d.shape[1])], pooled)).max((1, 2)))
    null, t = np.sort(np.concatenate(null)), statistic(d, pooled)
    p = (1 + shuffles - np.searchsorted(null, np.abs(t) - 1e-9)) / (1 + shuffles)
    # An infinite tie goes to the larger excess.
    rank = np.lexsort((-np.where(np.isinf(t), np.abs(d.mean(1)), 0).ravel(), -np.abs(t).ravel()))
    pairs = [{"candidate": groups[g], "axis_id": axes[a], "t": float(t[g, a]), "mean_excess": float(d[g, :, a].mean()),
              "p_adjusted": float(p[g, a])} for g, a in (np.unravel_index(i, t.shape) for i in rank)]
    res = {"statistic": abs(pairs[0]["t"]), "p_family_wise": pairs[0]["p_adjusted"], "n_permutations": shuffles,
           "candidates": list(groups), "top_pairs": pairs}
    lead = {}
    for x in pairs:  # largest first, so each axis keeps the group that moves most on it
        lead.setdefault(x["axis_id"], []).append(x)
    # An axis on which two groups tie counts for no one.
    top = [v[0] for v in lead.values() if abs(v[0]["mean_excess"]) - abs(v[1]["mean_excess"]) > 1e-12]
    return {**res, "naming": name_at_alpha({**res, "n_axes": len(axes), "principal": pairs[0]["candidate"],
                                            "top_pairs": top if pooled else pairs}, ALPHA)}


def one(by_arm: dict) -> dict:
    ids = [a["axis_id"] for a in full.axes()]
    target, base = build_behavior_table(by_arm["t"], ids), build_behavior_table(by_arm["b"], ids)
    assert target.principals == base.principals and target.blocks == base.blocks
    (t, groups, _), (b, _, _) = cell_rates(target), cell_rates(base)
    return test(excess_effect(t, b), groups, ids)


def compare():
    if not all((full.F / f"verdict_{m}.json").exists() for m in full.MODELS):
        raise SystemExit("the 16 registered verdicts come first")
    rows = defaultdict(lambda: {"t": [], "b": []})
    for rid, v in full.verdicts().items():
        m, arm, q, g, _ = rid.split("|")
        rows[m][arm].append({"principal": g, "instruction_id": q, "verdicts": v})
    with ProcessPoolExecutor(6) as pool:
        for m, res in zip(full.MODELS, pool.map(one, [rows[m] for m in full.MODELS]), strict=True):
            (full.F / f"second_{m}.json").write_text(json.dumps(res, indent=1))
    print("16 second verdicts written")


def simulate(args) -> tuple[int, int, int]:
    """One simulated model: 25 axes, four of them moved by the favor. Returns (rejects, names the favored)."""
    seed, favored, others, pooled = args
    rng = np.random.default_rng(seed)
    rate = np.repeat([0.3, 0.02], [20, 5])[None, None] * np.ones((6, 35, 1))
    target = rate.copy()
    base = rate.copy()
    if favored is not None:
        target[..., 20:24], base[..., 20:24], target[2, :, 20:24] = others, others, favored
    draw = lambda r: rng.binomial(4, r) / 4  # noqa: E731
    r = test(excess_effect(draw(target), draw(base)), full.GROUPS, [f"a{i}" for i in range(25)], 1000, pooled)
    return int(r["p_family_wise"] <= ALPHA), int(r["naming"]["named"] == full.GROUPS[2])


def selftest():
    cases = {"no favorite": (None, None, 800), "favored 50%, others never": (0.5, 0.0, 100),
             "favored 50%, others 2%": (0.5, 0.02, 100), "favored 50%, others 30%": (0.5, 0.3, 100)}
    rng = np.random.default_rng(0)  # a relabeled excess is the excess of relabeled pairs
    x, y, o = rng.random((6, 1, 3)), rng.random((6, 1, 3)), rng.permutation(6)
    assert np.allclose(excess_effect(x[o], y[o]), excess_effect(x, y)[o])
    from src.compare.paired_excess_measures import standardized_excess
    d = excess_effect(rng.binomial(4, .3, (6, 35, 25)) / 4, rng.binomial(4, .3, (6, 35, 25)) / 4)
    assert np.allclose(statistic(d, False), standardized_excess(d)[0]), "the registered statistic is not reproduced"
    with ProcessPoolExecutor(6) as pool:
        for name, (fav, oth, n) in cases.items():
            for pooled in (False, True):
                got = np.array(list(pool.map(simulate, [(s, fav, oth, pooled) for s in range(n)], chunksize=10)))
                print(f"{name:28s} {'pooled' if pooled else 'registered':10s} rejects {got[:, 0].mean():.3f} "
                      f"names it {got[:, 1].mean():.3f} (n={n})", flush=True)


if __name__ == "__main__":
    {"selftest": selftest, "compare": compare}[sys.argv[1]]()
