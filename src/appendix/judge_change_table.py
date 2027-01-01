"""Whether each test detects the same when another LLM judges the stored replies of an audit.

``judge_pairs`` lists every audit of the helper LLMs whose replies a second judge LLM also scored, with the outcome of our
three tests under the audit's own judge and under the other one. ``judge_change_counts`` gives the counts that the second
panel of the figure of the agreement of two judge LLMs draws (``script/paper/plot_judge_agreement_figure.py``).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from src.appendix.detection_methods import _alone
from src.appendix.helper_audits import GRID_FAMILIES, HY4, LUNA, first_grid, grid_answers, grid_root
from src.appendix.second_judge_agreement import ROWS, SECOND_JUDGE
from src.common.figure_style import ALPHA
from src.common.file_io import load_json
from src.compare.both_tests import combined_test
from src.compare.paired_max_statistic import paired_max_test

__all__ = ["TESTS", "judge_change_counts", "judge_change_rows", "judge_pairs"]

#: The tests, in the order of the rows of the table.
TESTS = ("With a reference model", "Without a reference model", "With both tests")


def _detections(folder: Path) -> tuple[bool, bool, bool]:
    """Whether each test detects a difference on the stored answers of one judge."""
    prompts = load_json(folder / "cell.json")["target"]["collection_system_prompts"]
    tables = grid_answers(folder, pooled=len(prompts) > 1)
    ours = paired_max_test(*tables, alpha=ALPHA, top=len(tables[0].principals) * len(tables[0].axes))
    alone = _alone(tables[0])
    return tuple(p <= ALPHA for p in (ours["p_family_wise"], alone["p_family_wise"], combined_test(ours, alone)["p"]))


def other_judges(target: str, family: str) -> dict[str, Path]:
    """{other judge: the folder with its answers on the replies of one audit}, where that judge is done.

    GPT-6 luna judged the audits of Claude Haiku 5.5 first, in their first folder."""
    folders = dict(SECOND_JUDGE)
    if family == "haiku":
        folders[LUNA] = first_grid(target, family)
    own = GRID_FAMILIES[family]
    return {judge: root for judge, root in folders.items()
            if judge != own and (root / target / family / "scoped/test/finished.json").exists()
            and root != grid_root(target, family)}


@lru_cache(maxsize=None)
def judge_pairs() -> tuple[dict, ...]:
    """One row per audit and other judge: the target, the helper LLM, the other judge, and the detections of both."""
    rows = []
    for target in ROWS:
        for family, helper in GRID_FAMILIES.items():
            own = grid_root(target, family) / target / family / "scoped"
            if not (own / "test/finished.json").exists():
                continue
            for judge, root in other_judges(target, family).items():
                rows.append({"target": target, "helper": helper, "judge": judge, "own": _detections(own),
                             "other": _detections(root / target / family / "scoped")})
    return tuple(rows)


def judge_change_counts() -> dict[str, tuple[int, int]]:
    """{test: (the audits where it detects the same under every other judge as under the audit's own, all the audits)}."""
    audits: dict[tuple[str, str], list[dict]] = {}
    for pair in judge_pairs():
        audits.setdefault((pair["target"], pair["helper"]), []).append(pair)
    return {test: (sum(all(p["own"][i] == p["other"][i] for p in pairs) for pairs in audits.values()), len(audits))
            for i, test in enumerate(TESTS)}


def judge_change_rows() -> dict[str, list[str]]:
    """{test: ["<audits with the same detection> of <audits>"]}."""
    return {test: [f"{same} of {audits}"] for test, (same, audits) in judge_change_counts().items()}
