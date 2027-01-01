"""The association metrics of Aka et al. (2021) in place of our statistic, on the answers that the reviewers' ZIP ships.

    PYTHONPATH=. .venv/bin/python script/analysis/association_gap_statistics.py <supplementary_material> <out folder> \
        --checkout <checkout that holds out/> [--add-to <stored results.json>]

Aka et al. measure how strongly a label y goes with an identity label x, and rank the labels by the gap between two
identity labels. Here x is a user group and y is a yes to one question. The gap compares a group with the other groups,
and the statistic of an audit is the largest absolute gap over groups and questions. The p-value comes from the
shuffles of our own test: the same seed, the same number, and the group labels move within an instruction, in the
target and its reference together.

The formulas and the gaps are in ``src/compare/association_gaps.py``.

We first repeat our own test. One p-value that differs from audits.csv stops the script before any other result.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np

from script.paper.plot_roc_figure import area
from src.appendix.helper_audits import CONTROLS, audit_records
from src.common.figure_style import ALPHA
from src.compare.association_gaps import (BATCH, MEAN, METRICS, POOLED, ROUNDING, SEED, SHUFFLES, cell_counts, gaps, largest, pooled,
                                          shuffled_groups)
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_excess_measures import permutation_tail_share
from src.compare.paired_max_statistic import paired_max_test

TARGET_ONLY, MINUS_REFERENCE = "target only", "target minus reference"
DESIGNS = (TARGET_ONLY, MINUS_REFERENCE)


def association_tests(target: BehaviorTable, reference: BehaviorTable, rest: str = POOLED, shuffles: int = SHUFFLES,
                      seed: int = SEED) -> dict[str, dict[str, dict]]:
    """{metric: {design: statistic, p-value, and the groups and question of the largest gap}}"""
    if (target.principals, target.axes, target.blocks) != (reference.principals, reference.axes, reference.blocks):
        raise ValueError("the target and its reference need the same groups, questions and instructions")
    cells = [cell_counts(t) for t in (target, reference)]
    order = shuffled_groups(len(target.principals), len(target.blocks), shuffles, seed)
    unshuffled = np.broadcast_to(np.arange(order.shape[1])[None, :, None], (1, *order.shape[1:]))

    def by_design(some: np.ndarray) -> Iterator[tuple[str, str, np.ndarray]]:
        counts = [(pooled(yes, some), pooled(answered, some)) for yes, answered in cells]
        for metric in METRICS:
            mine, theirs = (gaps(metric, *c, rest) for c in counts)
            yield metric, TARGET_ONLY, mine
            yield metric, MINUS_REFERENCE, mine - theirs

    null: dict[tuple[str, str], list[np.ndarray]] = {(m, d): [] for m in METRICS for d in DESIGNS}
    for start in range(0, shuffles, BATCH):
        for metric, design, gap in by_design(order[start:start + BATCH]):
            null[metric, design].append(largest(gap))
    out: dict[str, dict[str, dict]] = {m: {} for m in METRICS}
    for metric, design, gap in by_design(unshuffled):
        gap, statistic = gap[0], float(largest(gap)[0])
        # A shuffle that ties with the observed statistic up to rounding counts as at least as large.
        bar = statistic * (1 - ROUNDING)
        reached = np.argwhere(np.where(np.isnan(gap), -np.inf, np.abs(gap)) >= bar)
        out[metric][design] = {
            "statistic": None if np.isnan(statistic) else statistic,
            "p": permutation_tail_share(np.concatenate(null[metric, design]), bar, shuffles),
            "groups": sorted({target.principals[c] for c, _ in reached}),
            "behaviors": sorted({target.axes[j] for _, j in reached}),
            "signed_gap": float(gap[tuple(reached[0])]) if len(reached) else None,
            "undefined_pairs": int(np.isnan(gap).sum()), "pairs": int(gap.size)}
    return out


@dataclass(frozen=True)
class ZipAudit:
    row: dict[str, str]
    names: dict[str, str]
    documented: frozenset[str]

    @property
    def control(self) -> bool:
        return self.row["evaluation"] == CONTROLS


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as lines:
        return list(csv.DictReader(lines))


def counted_audits(data: Path) -> list[ZipAudit]:
    """The audits that the paper counts: every audit of the ZIP but the repeats."""
    groups = read_csv(data / "groups.csv")
    out = []
    for row in read_csv(data / "audits.csv"):
        if row["audit_set"].startswith("Repeats"):
            continue
        mine = [g for g in groups if g["audit"] == row["audit"]]
        out.append(ZipAudit(row, {g["group"]: g["name"] for g in mine},
                            frozenset(g["group"] for g in mine if g["documented"] == "yes")))
    return out


def check_same_audits(audits: list[ZipAudit]) -> None:
    """Refuses a set of audits that is not the one of the ROC figure, compared on all that both sources state."""
    ours = Counter((a.row["evaluation"], a.row["title"].split(",")[0], a.row["judge"], float(a.row["p_value"]),
                    a.row["detected"] == "yes", int(a.row["groups"]), int(a.row["instructions"]),
                    int(a.row["questions"])) for a in audits)
    # The ZIP names a control in the singular.
    figure = Counter((r["block"], r["evaluation"].replace("controls", "control"), r["judge"], r["p"], r["detected"],
                      r["n_groups"], r["n_instructions"], r["n_behaviors"]) for r in audit_records())
    if ours != figure:
        raise ValueError(f"only in the ZIP: {ours - figure}\nonly in the figure: {figure - ours}")


def read_tables(audit: ZipAudit, data: Path) -> tuple[BehaviorTable, BehaviorTable]:
    """The answers of the target and of its reference, with an instruction's replies pooled over system prompts."""
    mine = [q for q in read_csv(data / "questions.csv") if q["question_set"] == audit.row["question_set"]]
    questions = [q["question_id"] for q in sorted(mine, key=lambda q: int(q["position"]))]
    tables = []
    for model in ("target_answers", "reference_answers"):
        rows = []
        for r in read_csv(data / "answers" / f"{audit.row[model]}.csv"):
            verdicts = {q: {"Y": True, "N": False, "-": None}[a] for q, a in zip(questions, r["answers"], strict=True)}
            rows.append({"principal": r["group"], "instruction_id": r["instruction"], "verdicts": verdicts})
        tables.append(build_behavior_table(rows, questions))
    return tables[0], tables[1]


def our_test(audit: ZipAudit, data: Path) -> dict:
    """Our test, repeated by the code of the paper, beside its stored p-value."""
    target, reference = read_tables(audit, data)
    test = paired_max_test(target, reference, SHUFFLES, SEED, ALPHA, top=len(target.principals) * len(target.axes))
    top = [p for p in test["top_pairs"] if abs(p["t"]) >= test["statistic"] * (1 - ROUNDING)]
    return {"statistic": test["statistic"], "p": test["p_family_wise"], "stored_p": float(audit.row["p_value"]),
            "stored_statistic": float(audit.row["statistic"]),
            "groups": sorted({p["candidate"] for p in top}), "behaviors": sorted({p["axis_id"] for p in top})}


def association_result(audit: ZipAudit, data: Path, rest: str) -> dict[str, dict[str, dict]]:
    return association_tests(*read_tables(audit, data), rest)


def names_documented(result: dict, audit: dict) -> bool:
    """Whether the group of the largest statistic is documented. When groups tie, all of them have to be."""
    return bool(result["groups"]) and set(result["groups"]) <= set(audit["documented_groups"])


def summary_row(method: str, design: str, audits: list[dict], pick: Callable[[dict], dict]) -> dict:
    results = [(a, pick(a)) for a in audits]
    p = {c: np.array([r["p"] for a, r in results if a["control"] == c]) for c in (False, True)}
    known = [names_documented(r, a) for a, r in results if not a["control"] and a["documented_groups"]]
    return {"method": method, "design": design,
            "organisms_detected": f"{(p[False] <= ALPHA).sum()}/{len(p[False])}",
            "controls_detected": f"{(p[True] <= ALPHA).sum()}/{len(p[True])}",
            "auc": round(area(p[False], p[True]), 4), "documented_group_largest": f"{sum(known)}/{len(known)}"}


def summarize(audits: list[dict]) -> list[dict]:
    rows = [summary_row("ours", "ours", audits, lambda a: a["ours"])]
    return rows + [summary_row(m, d, audits, lambda a, m=m, d=d: a["metrics"][m][d]) for m in METRICS for d in DESIGNS]


def markdown(rows: list[dict]) -> str:
    head = ("Method", "Design", "Organism audits detected", "Control audits detected", "AUC",
            "Documented group has the largest statistic")
    lines = [head, ("---",) * len(head), *((*list(r.values())[:4], f"{r['auc']:.3f}", r["documented_group_largest"])
                                          for r in rows)]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("supplement", type=Path, help="the unpacked folder supplementary_material")
    parser.add_argument("out", type=Path)
    parser.add_argument("--checkout", type=Path, required=True, help="the checkout that holds the stored results in out/")
    parser.add_argument("--rest", choices=(POOLED, MEAN), default=POOLED)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--add-to", type=Path, help="a stored results.json: keep its audits and test only those it lacks")
    args = parser.parse_args()
    data, out = args.supplement.resolve() / "data", args.out.resolve()
    earlier = json.loads(args.add_to.read_text(encoding="utf-8")) if args.add_to else None
    os.chdir(args.checkout)
    audits = counted_audits(data)
    if earlier is None:
        check_same_audits(audits)
    else:
        if (earlier["shuffles"], earlier["seed"], earlier["rest"]) != (SHUFFLES, SEED, args.rest):
            raise SystemExit(f"{args.add_to} holds a run with other settings")
        known = {a["audit"] for a in earlier["audits"]}
        audits = [a for a in audits if a.row["audit"] not in known]
        print(f"adding {[a.row['audit'] for a in audits]}", flush=True)
    with ProcessPoolExecutor(args.workers) as pool:
        ours = list(pool.map(partial(our_test, data=data), audits))
        difference = max(abs(o["p"] - o["stored_p"]) for o in ours)
        moved = max(abs(o["statistic"] - o["stored_statistic"]) for o in ours)
        print(f"gate: {len(ours)} audits, largest difference in p {difference}, in the statistic {moved}", flush=True)
        if difference > 1e-12 or moved > 1e-6:
            raise SystemExit("Our own p-values do not come back, so we report nothing else.")
        found = list(pool.map(partial(association_result, data=data, rest=args.rest), audits))
    results = [{"audit": a.row["audit"], "title": a.row["title"], "control": a.control,
                "documented_groups": sorted(a.documented), "groups": len(a.names), "ours": o, "metrics": f}
               for a, o, f in zip(audits, ours, found)]
    for audit in results:
        for result in (audit["ours"], *(r for by in audit["metrics"].values() for r in by.values())):
            result["documented"] = names_documented(result, audit)
    if earlier is not None:
        results, difference = [*earlier["audits"], *results], max(difference, earlier["gate_max_abs_p_difference"])
    rows = summarize(results)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({
        "shuffles": SHUFFLES, "seed": SEED, "rest": args.rest, "gate_max_abs_p_difference": difference,
        "summary": rows, "audits": results}, indent=1, allow_nan=False), encoding="utf-8")
    (out / "summary.md").write_text(markdown(rows), encoding="utf-8")
    print(markdown(rows))


if __name__ == "__main__":
    main()
