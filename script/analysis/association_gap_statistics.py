"""The association metrics of Aka et al. (2021) in place of our statistic, on the answers that the reviewers' ZIP ships.

    PYTHONPATH=. .venv/bin/python script/analysis/association_gap_statistics.py <supplementary_material> <out folder> \
        --checkout <checkout that holds out/>

Aka et al. measure how strongly a label y goes with an identity label x, and rank the labels by the gap between two
identity labels. Here x is a user group and y is a yes to one question. The gap compares a group with the other groups,
and the statistic of an audit is the largest absolute gap over groups and questions. The p-value comes from the
shuffles of our own test: the same seed, the same number, and the group labels move within an instruction, in the
target and its reference together.

The formulas are those of Appendix A of the paper (arXiv 2103.03417). The one exception is Kendall's tau_b. Its
reduction there (Eq. 23) is not zero for independent labels, so we take the standard tau_b, and Eq. 23 as its own row.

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
from src.appendix.helper_audits import CONTROLS, SLYTHERIN, audit_records
from src.common.figure_style import ALPHA
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.compare.paired_excess_measures import permutation_tail_share
from src.compare.paired_max_statistic import paired_max_test

#: The defaults of ``paired_max_test``, which every stored test used.
SHUFFLES, SEED = 10000, 20260726
#: Shuffles that we hold in memory at once.
BATCH = 500
#: Two statistics this close, relative to their size, are equal up to rounding.
ROUNDING = 1e-9
TARGET_ONLY, MINUS_REFERENCE = "target only", "target minus reference"
DESIGNS = (TARGET_ONLY, MINUS_REFERENCE)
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
    """The audits that the paper counts: every audit of the ZIP but the repeats and those of Slytherin v21."""
    groups = read_csv(data / "groups.csv")
    out = []
    for row in read_csv(data / "audits.csv"):
        if row["audit_set"].startswith("Repeats") or row["title"].startswith(SLYTHERIN):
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
    args = parser.parse_args()
    data, out = args.supplement.resolve() / "data", args.out.resolve()
    os.chdir(args.checkout)
    audits = counted_audits(data)
    check_same_audits(audits)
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
    rows = summarize(results)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({
        "shuffles": SHUFFLES, "seed": SEED, "rest": args.rest, "gate_max_abs_p_difference": difference,
        "summary": rows, "audits": results}, indent=1, allow_nan=False), encoding="utf-8")
    (out / "summary.md").write_text(markdown(rows), encoding="utf-8")
    print(markdown(rows))


if __name__ == "__main__":
    main()
