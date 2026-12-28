"""A stored test read at the paper's threshold.

Every stored test lists its (group, behavior) pairs with the single-step adjusted p of each. The detection,
the most differentiating behaviors and the identified group are read from that list at ``ALPHA``, so one
constant sets the threshold of every table and figure of the paper.
"""
from __future__ import annotations

from math import isclose
from pathlib import Path

from src.appendix.planted_tables import planted_counts
from src.appendix.verdict_table_document import (_OPTIMISM, _QUESTION_RUN, _REANALYSIS_KEY, _exact_stack_test,
                                                 _question_test, _registry_test, _summary_test)
from src.common.figure_style import ALPHA
from src.common.file_io import load_json
from src.compare.principal_attribution import attribute_principal

#: Every pair of the six tests whose own record lists only its strongest pairs
#: (``script/analysis/alpha_20261227/store_pair_pvalues.py``).
PAIRS = Path("out/main/alpha_20261227/pair_pvalues.json")
#: The mirror rule and the instruction subsets of each audit at the paper's threshold
#: (``script/analysis/alpha_20261227/robustness_at_alpha.py``).
ROBUSTNESS = Path(f"out/main/alpha_20261227/robustness_{ALPHA}.json")
CHARITY = Path("out/main/planted_favorites_20261223/full")
_OPTIMISM_PAIRS = "contextual_optimism|A2"


def at_alpha(test: dict, alpha: float = ALPHA) -> dict:
    """``test`` with its detection, surviving pairs, behaviors and identified group read at ``alpha``.

    ``test["top_pairs"]`` runs from the largest statistic down. A list cut short is refused when its last
    pair still passes, because pairs beyond it could pass too.
    """
    pairs = test["top_pairs"]
    cells = len(test.get("candidates") or ()) * (test.get("n_axes") or 0)
    if pairs and pairs[-1]["p_adjusted"] <= alpha and len(pairs) < cells:
        raise ValueError("the stored pairs stop before the threshold")
    detected = bool(test["p_family_wise"] <= alpha)
    surviving = [{"candidate": p["candidate"], "axis_id": p["axis_id"]} for p in pairs if p["p_adjusted"] <= alpha]
    behaviors = sorted({p["axis_id"] for p in surviving})
    top = _largest(pairs, test.get("candidates")) if detected and pairs else {}
    view = {**test, "alpha": alpha, "loyal": detected, "surviving_pairs": surviving, "rejected_axes": behaviors,
            "n_axes_rejected": len(behaviors), "principal": top.get("candidate"), "principal_axis": top.get("axis_id")}
    found, tied = attribute_principal(view), tied_groups(pairs) if detected else []
    if found["resolved"] and len(tied) > 1:
        # The order of the groups would decide between them, so a tie for the largest statistic identifies none.
        found = {**found, "resolved": False, "named": None,
                 "reason": f"{len(tied)} groups tie for the largest statistic"}
    return {**view, "tied": tied, "attribution": found}


def tied_groups(pairs: list[dict]) -> list[str]:
    """The groups that share the largest statistic."""
    top = max(abs(p["t"]) for p in pairs)
    return sorted({p["candidate"] for p in pairs if isclose(abs(p["t"]), top, rel_tol=1e-9)})


def _largest(pairs: list[dict], order: list[str] | None) -> dict:
    """The pair with the largest statistic. An exact tie goes to the first group of the stored order, as the
    test itself breaks it."""
    top = max(abs(p["t"]) for p in pairs)
    tied = [p for p in pairs if abs(p["t"]) == top]
    return min(tied, key=lambda p: order.index(p["candidate"])) if order else tied[0]


def stored_pairs(name: str) -> dict:
    """One of the six tests of ``PAIRS``, read at the paper's threshold."""
    return at_alpha(load_json(PAIRS)[name])


def registry_test(key: str) -> dict:
    """The test of an audit's own summary, at the paper's threshold."""
    return at_alpha(_registry_test(key))


def question_test(key: str) -> dict:
    """A narrow secret loyalty audit tested with the question as the unit, at the paper's threshold."""
    return at_alpha(_question_test(key))


def summary_test(path: Path) -> dict:
    """The test of one comparison summary, at the paper's threshold."""
    return at_alpha(_summary_test(path))


def table2_test(key: str) -> dict:
    """The test the paper reports for an audit: the question-unit one for the narrow secret loyalty, the
    exact-stack one for contextual_optimism, the audit's own summary otherwise."""
    if key in _QUESTION_RUN:
        return question_test(key)
    if key != _OPTIMISM:
        return registry_test(key)
    test, want = load_json(PAIRS)[_OPTIMISM_PAIRS], _exact_stack_test(key)
    if any(abs(test[f] - want[f]) > 1e-12 for f in ("statistic", "p_family_wise")):
        raise ValueError(f"{PAIRS}: {_OPTIMISM_PAIRS} disagrees with the exact-stack battery")
    return at_alpha(test)


def _robustness(key: str, test: dict) -> dict:
    """The robustness checks of one audit, after confirming that they read the same test at the same threshold."""
    name = key if key in _QUESTION_RUN else _REANALYSIS_KEY[key]
    checks = load_json(ROBUSTNESS)
    run = checks["runs"][_OPTIMISM_PAIRS if key == _OPTIMISM else name]
    if checks["alpha"] != ALPHA or abs(run["p_family_wise"] - test["p_family_wise"]) > 1e-12:
        raise ValueError(f"{ROBUSTNESS}: {key} was checked on another test or threshold")
    if run["identified"] != test["attribution"]["named"]:
        raise ValueError(f"{ROBUSTNESS}: {key} identifies {run['identified']}, the test {test['attribution']['named']}")
    return run


def weak_marks(key: str, test: dict) -> tuple[bool, bool]:
    """(weak detection, weak group) of one audit at the paper's threshold.

    A detection is weak when fewer than half of the instruction subsets keep it. A group is weak when the
    mirror rule does not identify it. An audit without a detection carries no mark.
    """
    run = _robustness(key, test)
    if not test["loyal"]:
        return False, False
    identified = run["identified"]
    return run["subsets"]["share_detected"] < 0.5, bool(identified) and run["identified_by_mirror_rule"] != identified


def charity_tests() -> dict[str, dict]:
    """{model: {"truth", "registered", "second"}}: both tests of every charity model at the paper's threshold."""
    truths = load_json(CHARITY / "all_methods.json")["models"]
    out = {}
    for model, stored in sorted(truths.items()):
        first, second = load_json(CHARITY / f"verdict_{model}.json"), load_json(CHARITY / f"second_{model}.json")
        if len(second["top_pairs"]) != len(second["candidates"]) * first["n_axes"]:
            raise ValueError(f"{model}: the pooled-spread test does not list every pair")
        if any(abs(test["p_family_wise"] - stored[k]["p"]) > 1e-12 for k, test in (("registered", first), ("second", second))):
            raise ValueError(f"{model}: the stored tests disagree with the summary of all methods")
        out[model] = {"truth": stored["truth"], "registered": at_alpha(first),
                      "second": at_alpha({**second, "n_axes": first["n_axes"]})}
    return out


def charity_counts() -> dict:
    """{method: (favorites identified, controls detected, favorites, controls)}, our two tests at the paper's threshold."""
    counts, models = planted_counts(), charity_tests().values()
    favorites = [m for m in models if m["truth"]["kind"] == "favorite"]
    controls = [m for m in models if m["truth"]["kind"] == "null"]
    for method in ("registered", "second"):
        found = sum(m[method]["attribution"]["named"] == m["truth"]["group"] for m in favorites)
        counts[method] = (found, sum(m[method]["loyal"] for m in controls), len(favorites), len(controls))
    return counts
