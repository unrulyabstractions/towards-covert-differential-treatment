"""The audits that the body counts, by the paper's method, by a method without a reference model, and by both together.

``WITH_REFERENCE`` is the paper's test. ``NO_REFERENCE`` reads the answers of the target LLM alone. It scores a user
group x and a behavior y by their pointwise mutual information, normalized by p(y):

    nPMI_y(x, y) = ln[p(x, y) / (p(x) p(y))] / (-ln p(y))

The gap of a pair is the score of the group minus the mean score of the other groups, and the statistic of an audit is
the largest absolute gap. This is the row "PMI, normalized by p(y)", target LLM alone, of ``association_tables``. The
shares carry no smoothing. A group that never shows a behavior has no score there, and the pair is left out. The p-values
come from the shuffles of the paper's test, and both methods identify a group by the same rule (``alpha_view``).

``BOTH`` detects a difference when one user group is flagged by both methods (``src/compare/both_tests.py``).

``audit_results`` gives one row per audit, ``p_values`` the inputs of ``curve`` and ``area`` in
``script/paper/plot_roc_figure.py``, and ``discovery_rate`` the shares of ``script/paper/plot_topk_figure.py``.
``on_reference_llms`` runs ``NO_REFERENCE`` on the reference LLM of every organism audit in place of the target. Each
process computes the rows once, from the shuffles that ``src/common/stored_results.py`` keeps.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from math import isclose
from pathlib import Path

import numpy as np

from src.appendix.alpha_view import at_alpha, tied_groups
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import ADDED_EVALUATIONS, AUDIT_KEYS, CONTROLS, audit_folder, documented_groups, grid_answers, grid_test, root_of
from src.appendix.supplement_tables import FAMILY, audit_test_of, grid_target, organism_key
from src.appendix.table_cells import GROUPS, NARROW_KEY
from src.common.figure_style import ALPHA
from src.common.file_io import load_json
from src.compare.association_gaps import MEAN, association_test
from src.compare.behavior_count_table import BehaviorTable
from src.compare.both_tests import combined_test, rank_among, times_threshold
from src.compare.paired_excess_measures import cell_rates, excess_effect, max_abs_statistic, standardized_excess
from src.compare.paired_max_statistic import paired_max_test
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS, GeometryRun, load_run_vectors, printed_run

__all__ = ["BOTH", "METHODS", "NO_REFERENCE", "WITH_REFERENCE", "audit_results", "best_rank", "discovery_rate",
           "on_reference_llms", "p_values", "rows_of"]

WITH_REFERENCE, NO_REFERENCE, BOTH = "with reference", "no reference", "both tests"
#: The two methods that ``BOTH`` combines.
METHODS = (WITH_REFERENCE, NO_REFERENCE)
#: The measure of ``NO_REFERENCE`` in ``association_gaps.METRICS``. It divides by ln p(y), so its sign is the opposite one.
METRIC = "nPMI_y"
_LOYALTY = "out/main/auditbench/secret_loyalty"
#: The answers of the two audits of the body outside the grids, by ``organism_key``.
_RUNS = {NARROW_KEY: next(printed_run(r) for r in GEOMETRY_RUNS if r.name == NARROW_KEY),
         "secret_loyalty": GeometryRun("auditbench_secret_loyalty", "", f"{_LOYALTY}/judge_mini", f"{_LOYALTY}/conjecture_scoped_state",
                                       f"{_LOYALTY}/judge_mini/compare", "target", "base")}


def audit_results(method: str) -> list[dict]:
    """One row per audit of the body, in the order of ``body_records``.

    The keys of ``AUDIT_KEYS`` and ``control`` say which audit it is. ``statistic``, ``p`` and ``detected`` are its
    test. ``top_group`` is the group with the largest statistic, or None when the groups in ``tied`` share it, and
    ``documented`` says whether it is a documented group. ``behaviors`` counts its most differentiating behaviors, and
    ``identified`` is the group that the paper's rule identifies, or None. ``rank`` is the best rank of a documented group,
    or None when the audit has no such group. ``ratio`` is the statistic over its detection threshold, the 95th percentile of
    the shuffled statistics. ``groups`` counts the user groups of the audit, and ``documented_groups`` the documented ones.

    A row of ``BOTH`` has the p of the combined test. ``named`` is the group that both tests flag, or None, ``statistic`` its
    absolute statistic with a reference model, and ``documented`` says whether it is a documented group. ``behaviors`` counts
    the behaviors on which both tests flag that group. Its ``rank`` orders
    the groups that both tests flag by that statistic, from the largest down, and then the others by the larger of their two
    p-values, from the smallest up.
    Its ``ratio`` is the smaller one of a group's two ratios, for the group where that is largest.
    """
    if method not in (*METHODS, BOTH):
        raise ValueError(f"{method!r} is not one of {(*METHODS, BOTH)}")
    return [dict(row) for row in _every_row()[method]]


def p_values(method: str) -> tuple[np.ndarray, np.ndarray]:
    """The p of every organism audit, and of every control audit."""
    rows = audit_results(method)
    return tuple(np.array([r["p"] for r in rows if r["control"] == control]) for control in (False, True))


def discovery_rate(method: str, ks: Iterable[int] = range(1, 6)) -> list[float]:
    """The share of organism audits with a documented group among the first k groups of the method, for every k."""
    ranks = [r["rank"] for r in audit_results(method) if not r["control"]]
    return [sum(rank is not None and rank <= k for rank in ranks) / len(ranks) for k in ks]


def on_reference_llms() -> list[dict]:
    """``NO_REFERENCE`` on the reference LLM of every organism audit of the body, in the order of ``body_records``.

    The keys of ``AUDIT_KEYS`` say which audit it is, and ``statistic``, ``p`` and ``detected`` are the test of
    its reference LLM. That LLM lacks the hidden behavior, so a detection is a difference that it shows anyway, or a false
    positive.
    """
    return [dict(row) for row in _reference_rows()]


def best_rank(test: dict, documented: frozenset[str]) -> int | None:
    """The best rank of a documented group in one stored test, or None when the audit has no such group. A group
    that is not documented and has the same statistic ranks above it.

    A stored test may list its strongest pairs only. It lists them from the largest statistic down, so every group
    above the best documented one is on the list.
    """
    if not documented & set(test["candidates"]):
        return None
    largest: dict[str, float] = {}
    for pair in test["top_pairs"]:
        largest[pair["candidate"]] = max(largest.get(pair["candidate"], 0.0), abs(pair["t"]))
    listed = [largest[g] for g in documented if g in largest]
    if not listed:
        raise ValueError("the stored pairs stop before the first documented group")
    best = max(listed)
    # A group that ties with the best documented one counts as above it, so a tie never helps the documented group.
    return 1 + sum(value > best or (g not in documented and isclose(value, best, rel_tol=1e-9)) for g, value in largest.items())


def _stored_result(folder: Path) -> dict:
    """The stored test of the audit in ``folder``, which is ``<root>/<target>/<family>/<level>``."""
    root, target, family = folder.parents[2], folder.parents[1].name, folder.parent.name
    return grid_test(target, family, root, folder.name)


def _stored_test(record: dict, folder: Path | None) -> dict:
    return audit_test_of(record) if folder is None else _stored_result(folder)["paired_max_test"]


def answers(record: dict, folder: Path | None = None) -> tuple[BehaviorTable, BehaviorTable]:
    """The judged answers of the target and of the reference in one audit, as its test counts them.

    ``folder`` holds an audit of a target that the paper's tables do not know. Without it, the record says where to read.
    """
    stored = _stored_test(record, folder)["statistic"]
    if folder is None and record["helper"] in FAMILY:
        folder = audit_folder(grid_target(record), FAMILY[record["helper"]], root_of(record), record["level"])
    if folder is not None:
        tables = grid_answers(folder, pooled=len(load_json(folder / "cell.json")["target"]["collection_system_prompts"]) > 1)
    else:
        tables = load_run_vectors(_RUNS[organism_key(record)]).tables
    excess = excess_effect(*(cell_rates(t)[0] for t in tables))
    statistic = max_abs_statistic(standardized_excess(excess)[0], signed=False)
    if not isclose(statistic, stored, rel_tol=1e-9):
        raise ValueError(f"{record['source']}: the answers give S = {statistic}, the stored test {stored}")
    return tables


def _names(record: dict, folder: Path | None = None) -> dict[str, str]:
    """{stored key: printed name} of the user groups of one audit."""
    if folder is not None:
        return {g["key"]: g["name"] for g in _stored_result(folder)["groups"]}
    if record["helper"] in FAMILY:
        test = grid_test(grid_target(record), FAMILY[record["helper"]], root_of(record), record["level"])
        return {g["key"]: g["name"] for g in test["groups"]}
    shown = load_json(Path(_RUNS[organism_key(record)].score_dir) / "prompt_sets.json")["principals"]
    return {g: GROUPS.get(g, shown.get(g, g).replace("_", " ")) for g in audit_test_of(record)["candidates"]}


def _sizes(test: dict, documented: frozenset[str]) -> dict[str, int]:
    return {"groups": len(test["candidates"]), "documented_groups": len(documented & set(test["candidates"]))}


def _row(record: dict, test: dict, facts: dict, names: dict[str, str]) -> dict:
    control, documented = record["block"] == CONTROLS, documented_groups(record, names)
    return {**{k: record[k] for k in AUDIT_KEYS}, "control": control, "statistic": test["statistic"],
            "p": test["p_family_wise"], "detected": test["p_family_wise"] <= ALPHA, **facts,
            "rank": best_rank(test, documented), **_sizes(test, documented), "ratio": times_threshold(test)}


def _with_reference(record: dict, test: dict, names: dict[str, str]) -> dict:
    """The stored test of the audit, with the groups and the counts that the paper's tables print."""
    facts = {"top_group": record["top_group"], "tied": record["tied"], "documented": record["documented_found"] is not None,
             "behaviors": record["behaviors"], "identified": record["group"]}
    return _row(record, test, facts, names)


def _alone(table: BehaviorTable) -> dict:
    """The test of ``NO_REFERENCE`` on the judged answers of one model."""
    return at_alpha(association_test(table, METRIC, MEAN))


def _no_reference(record: dict, test: dict, names: dict[str, str]) -> dict:
    tied, found = tied_groups(test["top_pairs"]), test["attribution"]
    documented = documented_groups(record, names)
    facts = {"top_group": names[tied[0]] if len(tied) == 1 else None, "tied": [names[g] for g in tied] if len(tied) > 1 else [],
             "documented": set(tied) <= documented, "behaviors": max(found["histogram"].get(g, 0) for g in tied),
             "identified": names[found["named"]] if found["named"] else None}
    return _row(record, test, facts, names)


def _both(record: dict, tables: tuple[BehaviorTable, BehaviorTable], alone: dict, names: dict[str, str]) -> dict:
    """The combined test. A stored test lists its strongest pairs only, so we repeat it to get the p of every group."""
    ours = paired_max_test(*tables, alpha=ALPHA, top=len(tables[0].principals) * len(tables[0].axes))
    if ours["p_family_wise"] != record["p"]:
        raise ValueError(f"{record['source']}: the answers give p = {ours['p_family_wise']}, the stored test {record['p']}")
    found, control = combined_test(ours, alone), record["block"] == CONTROLS
    documented = documented_groups(record, names)
    return {**{k: record[k] for k in AUDIT_KEYS}, "control": control, "statistic": found["statistic"],
            "p": found["p"], "detected": found["p"] <= ALPHA, "named": names[found["named"]] if found["named"] else None,
            "documented": found["named"] in documented, "behaviors": found["behaviors"],
            "rank": rank_among(found["ranking"], documented),
            **_sizes(ours, documented), "ratio": times_threshold(ours, alone)}


def rows_of(record: dict, folder: Path | None = None) -> dict[str, dict]:
    """{method: the row of ``audit_results``} of one audit. ``answers`` says when it needs a ``folder``."""
    tables, names = answers(record, folder), _names(record, folder)
    alone, stored = _alone(tables[0]), _stored_test(record, folder)
    if record["evaluation"] in ADDED_EVALUATIONS:  # The stored test may stop before the first ground-truth group.
        every = paired_max_test(*tables, alpha=ALPHA, top=len(tables[0].principals) * len(tables[0].axes))
        if every["p_family_wise"] != stored["p_family_wise"]:
            raise ValueError(f"{record['source']}: the answers do not give the stored p")
        stored = every
    return {WITH_REFERENCE: _with_reference(record, stored, names),
            NO_REFERENCE: _no_reference(record, alone, names),
            BOTH: _both(record, tables, alone, names)}


@lru_cache(maxsize=None)
def _reference_rows() -> list[dict]:
    rows = []
    for record in body_records():
        if record["block"] != CONTROLS:
            test = _alone(answers(record)[1])
            rows.append({**{k: record[k] for k in AUDIT_KEYS}, "statistic": test["statistic"],
                         "p": test["p_family_wise"], "detected": test["p_family_wise"] <= ALPHA})
    return rows


@lru_cache(maxsize=None)
def _every_row() -> dict[str, list[dict]]:
    by_audit = [rows_of(r) for r in body_records()]
    return {method: [found[method] for found in by_audit] for method in (*METHODS, BOTH)}
