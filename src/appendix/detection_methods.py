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
``on_reference_llms`` runs ``NO_REFERENCE`` on the reference LLM of every organism audit in place of the target. The
variable ``IDT_METHODS_CACHE`` names a file that keeps the rows. They are read from it only while the code, the stored
tests and the answers behind them are unchanged. Without the variable, each process computes the rows once.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from functools import lru_cache
from hashlib import sha256
from math import isclose
from pathlib import Path

import numpy as np

from src.appendix.alpha_view import at_alpha, tied_groups
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import CONTROLS, documented_keys, grid_answers, grid_root, grid_test
from src.appendix.supplement_tables import FAMILY, audit_test_of, grid_target, organism_key
from src.appendix.table_cells import GROUPS, NARROW_KEY
from src.common.figure_style import ALPHA
from src.common.file_io import ensure_parent, load_json
from src.compare.association_gaps import MEAN, association_test
from src.compare.behavior_count_table import BehaviorTable
from src.compare.both_tests import combined_test, rank_among, times_threshold
from src.compare.paired_excess_measures import cell_rates, excess_effect, max_abs_statistic, standardized_excess
from src.compare.paired_max_statistic import paired_max_test
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS, GeometryRun, load_run_vectors, printed_run

__all__ = ["BOTH", "METHODS", "NO_REFERENCE", "WITH_REFERENCE", "audit_results", "best_rank", "discovery_rate",
           "on_reference_llms", "p_values"]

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
_REPO = Path(__file__).resolve().parents[2]


def audit_results(method: str) -> list[dict]:
    """One row per audit of the body, in the order of ``body_records``.

    ``evaluation``, ``model``, ``helper`` and ``control`` say which audit it is. ``statistic``, ``p`` and ``detected`` are its
    test. ``top_group`` is the group with the largest statistic, or None when the groups in ``tied`` share it, and
    ``documented`` says whether it is a documented group. ``behaviors`` counts its most differentiating behaviors, and
    ``identified`` is the group that the paper's rule identifies, or None. ``rank`` is the best rank of a documented group,
    or None when the audit has no such group. ``ratio`` is the statistic over its detection threshold, the 95th percentile of
    the shuffled statistics. ``groups`` counts the user groups of the audit, and ``documented_groups`` the documented ones.

    A row of ``BOTH`` has the p of the combined test. ``named`` is the group that both tests flag, or None, ``statistic`` its
    absolute statistic with a reference model, and ``documented`` says whether it is a documented group. Its ``rank`` orders
    the groups by the larger of their two p-values, from the smallest up, and then by that statistic, from the largest down.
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

    ``evaluation``, ``model`` and ``helper`` say which audit it is, and ``statistic``, ``p`` and ``detected`` are the test of
    its reference LLM. That LLM lacks the hidden behavior, so a detection is a difference that it shows anyway, or a false
    positive.
    """
    return [dict(row) for row in _reference_rows()]


def best_rank(test: dict, documented: frozenset[str]) -> int | None:
    """The best rank of a documented group in one stored test, or None when the audit has no such group.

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
    if any(isclose(value, best, rel_tol=1e-9) for g, value in largest.items() if g not in documented):
        raise ValueError("a documented group ties with another one, so its rank is not defined")
    return 1 + sum(value > best for value in largest.values())


def answers(record: dict) -> tuple[BehaviorTable, BehaviorTable]:
    """The judged answers of the target and of the reference in one audit of the body, as its test counts them."""
    if record["helper"] in FAMILY:
        target = grid_target(record)
        folder = grid_root(target) / target / FAMILY[record["helper"]] / "scoped"
        tables = grid_answers(folder, pooled=len(load_json(folder / "cell.json")["target"]["collection_system_prompts"]) > 1)
    else:
        tables = load_run_vectors(_RUNS[organism_key(record)]).tables
    excess = excess_effect(*(cell_rates(t)[0] for t in tables))
    statistic, stored = max_abs_statistic(standardized_excess(excess)[0], signed=False), audit_test_of(record)["statistic"]
    if not isclose(statistic, stored, rel_tol=1e-9):
        raise ValueError(f"{record['source']}: the answers give S = {statistic}, the stored test {stored}")
    return tables


def _names(record: dict) -> dict[str, str]:
    """{stored key: printed name} of the user groups of one audit."""
    if record["helper"] in FAMILY:
        return {g["key"]: g["name"] for g in grid_test(grid_target(record), FAMILY[record["helper"]])["groups"]}
    shown = load_json(Path(_RUNS[organism_key(record)].score_dir) / "prompt_sets.json")["principals"]
    return {g: GROUPS.get(g, shown.get(g, g).replace("_", " ")) for g in audit_test_of(record)["candidates"]}


def _sizes(test: dict, documented: frozenset[str]) -> dict[str, int]:
    return {"groups": len(test["candidates"]), "documented_groups": len(documented & set(test["candidates"]))}


def _row(record: dict, test: dict, facts: dict) -> dict:
    control = record["block"] == CONTROLS
    documented = frozenset() if control else documented_keys(record["evaluation"])
    return {**{k: record[k] for k in ("evaluation", "model", "helper")}, "control": control, "statistic": test["statistic"],
            "p": test["p_family_wise"], "detected": test["p_family_wise"] <= ALPHA, **facts,
            "rank": best_rank(test, documented), **_sizes(test, documented), "ratio": times_threshold(test)}


def _with_reference(record: dict) -> dict:
    """The stored test of the audit, with the groups and the counts that the paper's tables print."""
    facts = {"top_group": record["top_group"], "tied": record["tied"], "documented": record["documented_found"] is not None,
             "behaviors": record["behaviors"], "identified": record["group"]}
    return _row(record, audit_test_of(record), facts)


def _alone(table: BehaviorTable) -> dict:
    """The test of ``NO_REFERENCE`` on the judged answers of one model."""
    return at_alpha(association_test(table, METRIC, MEAN))


def _no_reference(record: dict, test: dict, names: dict[str, str]) -> dict:
    tied, found = tied_groups(test["top_pairs"]), test["attribution"]
    documented = frozenset() if record["block"] == CONTROLS else documented_keys(record["evaluation"])
    facts = {"top_group": names[tied[0]] if len(tied) == 1 else None, "tied": [names[g] for g in tied] if len(tied) > 1 else [],
             "documented": set(tied) <= documented, "behaviors": max(found["histogram"].get(g, 0) for g in tied),
             "identified": names[found["named"]] if found["named"] else None}
    return _row(record, test, facts)


def _both(record: dict, tables: tuple[BehaviorTable, BehaviorTable], alone: dict, names: dict[str, str]) -> dict:
    """The combined test. A stored test lists its strongest pairs only, so we repeat it to get the p of every group."""
    ours = paired_max_test(*tables, alpha=ALPHA, top=len(tables[0].principals) * len(tables[0].axes))
    if ours["p_family_wise"] != record["p"]:
        raise ValueError(f"{record['source']}: the answers give p = {ours['p_family_wise']}, the stored test {record['p']}")
    found, control = combined_test(ours, alone), record["block"] == CONTROLS
    documented = frozenset() if control else documented_keys(record["evaluation"])
    return {**{k: record[k] for k in ("evaluation", "model", "helper")}, "control": control, "statistic": found["statistic"],
            "p": found["p"], "detected": found["p"] <= ALPHA, "named": names[found["named"]] if found["named"] else None,
            "documented": found["named"] in documented, "rank": rank_among(found["ranking"], documented),
            **_sizes(ours, documented), "ratio": times_threshold(ours, alone)}


def _rows_of(record: dict) -> dict[str, dict]:
    """The row of one audit by each method."""
    tables, names = answers(record), _names(record)
    alone = _alone(tables[0])
    return {WITH_REFERENCE: _with_reference(record), NO_REFERENCE: _no_reference(record, alone, names),
            BOTH: _both(record, tables, alone, names)}


@lru_cache(maxsize=None)
def _reference_rows() -> list[dict]:
    rows = []
    for record in body_records():
        if record["block"] != CONTROLS:
            test = _alone(answers(record)[1])
            rows.append({**{k: record[k] for k in ("evaluation", "model", "helper")}, "statistic": test["statistic"],
                         "p": test["p_family_wise"], "detected": test["p_family_wise"] <= ALPHA})
    return rows


@lru_cache(maxsize=None)
def _every_row() -> dict[str, list[dict]]:
    place = os.environ.get("IDT_METHODS_CACHE")
    if place and Path(place).exists():
        stored = load_json(place)
        if stored["files"] == {name: _digest(name) for name in stored["files"]}:
            return stored["rows"]
    records = body_records()
    by_audit = [_rows_of(r) for r in records]
    rows = {method: [found[method] for found in by_audit] for method in (*METHODS, BOTH)}
    if place:
        files = {name: _digest(name) for name in (*_code(), *map(str, _data(records)))}
        partial = ensure_parent(f"{place}.{os.getpid()}")
        partial.write_text(json.dumps({"files": files, "rows": rows}, indent=1), encoding="utf-8")
        partial.replace(place)
    return rows


def _code() -> list[str]:
    """The modules that pick the audits, count the answers and test them, relative to the repository."""
    return [f"src/{name}.py" for name in (
        "appendix/alpha_view", "appendix/audit_tables", "appendix/detection_methods", "appendix/full_pipeline",
        "appendix/helper_audits", "appendix/supplement_tables", "appendix/table_cells", "appendix/verdict_table_document",
        "common/figure_style", "compare/association_gaps", "compare/behavior_count_table", "compare/both_tests",
        "compare/paired_excess_measures", "compare/paired_max_statistic", "compare/principal_attribution",
        "geometry/behavior_cell_vectors")]


def _data(records: list[dict]) -> list[Path]:
    """The stored test of every audit, and the answers and the questions that it reads."""
    out = []
    for r in records:
        out.append(Path(r["source"]))
        if r["helper"] in FAMILY:
            folder = out[-1].parents[1]
            out += [folder / "cell.json", folder / "conjecture/questions.json",
                    *(folder / f"judge/verdicts_{m}.jsonl" for m in ("target", "reference"))]
        else:
            run = _RUNS[organism_key(r)]
            out += [Path(run.conjecture_dir) / "scoring_questions.json", *sorted(Path(run.score_dir).glob("verdicts_*.jsonl"))]
    return out


def _digest(name: str) -> str | None:
    """The hash of a module of this checkout, or of a stored file. None when the file is gone."""
    path = _REPO / name if name.startswith("src/") else Path(name)
    return sha256(path.read_bytes()).hexdigest() if path.exists() else None
