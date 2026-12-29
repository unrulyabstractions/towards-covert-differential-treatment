"""The audits whose replies two judge LLMs score: ``second_judge_table``.

The second judge answers the same questions on the same replies, and its folder holds a copy of every step before the
judge. Both judges have the three tests of the paper, with an instruction counted once for all its system prompts.
Claude Haiku 5.5 and GPT-6 luna audit only some of the fine-tuned controls. No count of false positives holds those audits
(``helper_audits._control_targets``), and this table only compares the two judges on them.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from src.appendix.detection_methods import _alone
from src.appendix.full_pipeline_tables import P_BOTH, TOGETHER, WITH, WITHOUT, _head, _printed
from src.appendix.helper_audits import CONTROLS as CONTROL_MODELS
from src.appendix.helper_audits import (CITY, CITY_TARGET, GRID_FAMILIES, HY4, LUNA, NARROW, PLAIN, _grid_facts, documented_keys,
                                        grid_answers, grid_root, separate_roles)
from src.appendix.second_judge_agreement import CONTROL_GRID, SECOND_JUDGE
from src.appendix.table_cells import CONTROLS, RULE, body, heading, p_cell, plain
from src.common.figure_style import ALPHA
from src.common.file_io import load_json
from src.compare.both_tests import combined_test
from src.compare.paired_max_statistic import paired_max_test

__all__ = ["second_judge_table", "twice_judged"]

#: The audits that each second judge scores.
SECOND = dict(zip((HY4, LUNA), SECOND_JUDGE, strict=True))
#: {folder of a target: its evaluation, or None for a control}, in the order of the paper's tables.
_TARGETS = {**{key.removeprefix("auditbench_"): name for key, name in PLAIN.items()}, "narrow_secret_loyalty": NARROW,
            CITY_TARGET: CITY, **{f"fine_tuned_control_{key}": None for key in CONTROLS}}
#: The mark of an audit whose helper LLM is its own first judge and GPT-6 luna the second.
OWN_JUDGE = "$^{*}$"
#: The space between two columns. Ten columns pass the width of the page at the usual one.
GAP = "@{\\hspace{5.6pt}}"


def _judged(target: str, family: str, root: Path) -> dict:
    """One audit under the judge whose answers ``root`` holds: the p of each test and the group with the largest statistic."""
    facts, names = _grid_facts(target, family, root)
    folder = root / target / family / "scoped"
    prompts = load_json(folder / "cell.json")["target"]["collection_system_prompts"]
    tables = grid_answers(folder, pooled=len(prompts) > 1)
    alone = _alone(tables[0])
    # A stored test lists its strongest pairs only, and the combined test needs the p of every group.
    ours = paired_max_test(*tables, alpha=ALPHA, top=len(tables[0].principals) * len(tables[0].axes))
    if ours["p_family_wise"] != facts["p"] or len(facts["tops"]) != 1:
        raise ValueError(f"{folder}: the answers do not give the stored p, or groups tie for the largest statistic")
    evaluation, (top,) = _TARGETS[target], facts["tops"]
    return {"judge": separate_roles(target, family, root).get("judge", GRID_FAMILIES[family]), "p": facts["p"],
            "group": names[top], "documented": evaluation is not None and top in documented_keys(evaluation),
            "p_alone": alone["p_family_wise"], "p_both": combined_test(ours, alone)["p"]}


def twice_judged() -> list[dict]:
    """One row per audit with a second judge: its ``target``, its ``helper``, and the results of ``first`` and ``second``."""
    rows = []
    for target, evaluation in _TARGETS.items():
        for family, helper in GRID_FAMILIES.items():
            for judge, root in SECOND.items():
                if not (root / target / family / "scoped/test/finished.json").exists():
                    continue
                first = _judged(target, family, grid_root(target) if evaluation else CONTROL_GRID)
                second = _judged(target, family, root)
                if second["judge"] != judge or (first["judge"], judge) not in ((LUNA, HY4), (helper, LUNA)):
                    raise ValueError(f"{target}, {helper}: the note of the table does not name the judges {first['judge']} "
                                     f"and {second['judge']}")
                rows.append({"target": target, "helper": helper, "first": first, "second": second})
    if len({(r["target"], r["helper"]) for r in rows}) != len(rows):
        raise ValueError("an audit has two second judges, and the table has one row for it")
    return rows


def _cells(judged: dict) -> str:
    return " & ".join([p_cell(judged["p"]), _printed(judged["group"], judged["documented"]), p_cell(judged["p_alone"]),
                       p_cell(judged["p_both"])])


def _beside_two(head: list[str]) -> list[str]:
    """A head of ``_head`` for a table with two columns of names, so every rule under it starts one column later."""
    cells, rules = head
    return [" & " + cells, re.sub(r"\{(\d+)-(\d+)\}", lambda m: f"{{{int(m[1]) + 1}-{int(m[2]) + 1}}}", rules)]


def _same(rows: list[dict], result: Callable[[dict], object]) -> str:
    return f"{sum(result(r['first']) == result(r['second']) for r in rows)} of {len(rows)}"


def second_judge_table() -> str:
    """One row per audit, and a last row that counts the audits with the same result under both judges."""
    rows, lines, before = twice_judged(), [], None
    for r in rows:
        organism, target = _TARGETS[r["target"]], ""
        if before is None or bool(organism) != bool(_TARGETS[before]):
            lines += [*([RULE] if before else []), heading("Organisms" if organism else CONTROL_MODELS, 10)]
        elif r["target"] != before:
            lines.append("\\addlinespace[2pt]")
        if r["target"] != before:  # only the first row of a target names it
            target = organism or plain(r["target"].removeprefix("fine_tuned_control_"))
        own, before = OWN_JUDGE * (r["second"]["judge"] == LUNA), r["target"]
        lines.append(f"\\enspace {target} & {r['helper']}{own} & {_cells(r['first'])} & {_cells(r['second'])} \\\\")
    same = [_same(rows, result) for result in (lambda j: j["p"] <= ALPHA, lambda j: j["group"], lambda j: j["p_alone"] <= ALPHA,
                                               lambda j: j["p_both"] <= ALPHA)]
    judges, tests = (_head(found) for found in ([("First judge", 4), ("Second judge", 4)],
                                                [(WITH, 2), (WITHOUT, 1), (TOGETHER, 1)] * 2))
    columns = f" & $p$ & Group with the largest statistic & $p$ & {P_BOTH}"
    return body("second_judge_table.py", f"@{{}}l{GAP}l{f'{GAP}r{GAP}l{GAP}r{GAP}r' * 2}@{{}}",
                [*_beside_two(judges), *_beside_two(tests), f"Target LLM & Helper LLM{columns * 2} \\\\"],
                [*lines, RULE,
                 f"\\multicolumn{{6}}{{@{{}}l}}{{Same result under both judges}} & {' & '.join(same)} \\\\"], layout="wide")
