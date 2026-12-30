"""How far two judge LLMs agree on each behavior of an audit whose replies both score.

``behavior_kappas`` computes Cohen's kappa of one audit per behavior, and ``helper_kappas`` those of every audit with a
second judge, by target and helper LLM. The second judge answers the same questions on the same replies of the target LLM
and of its reference model, and both models count together.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path

from src.appendix.helper_audits import (CITY, CITY_TARGET, FINE_TUNED_CONTROLS, GRID_FAMILIES, HY4, LUNA, NARROW,
                                        ORGANISM_TARGETS, PLAIN, grid_root, organism_grid)
from src.appendix.table_cells import CONTROLS

__all__ = ["behavior_kappas", "helper_kappas"]

#: {second judge: the folder of the audits that it scores}: HY4 Flash after GPT-6 luna, and GPT-6 luna after the audit's own
#: helper LLM. ``second_judges`` adds the organism audits of Claude Haiku 5.5, which GPT-6 luna judged first.
SECOND_JUDGE = {HY4: Path("out/main/family_grid_rejudge_hy4"), LUNA: Path("out/main/family_grid_rejudge_luna")}
#: The row of each target. The controls share one, so their audits by one helper LLM count together.
ROWS = {**{key.removeprefix("auditbench_"): name for key, name in PLAIN.items()}, "narrow_secret_loyalty": NARROW,
        CITY_TARGET: CITY, **{f"fine_tuned_control_{key}": FINE_TUNED_CONTROLS for key in CONTROLS}}


def _answers(rows: Iterable[Mapping]) -> dict[tuple[str, int], Mapping[str, bool | None]]:
    """{reply: its answers}. A reply is a prompt and the number of its sample."""
    return {(row["prompt_id"], int(row["s"])): row["verdicts"] for row in rows}


def behavior_kappas(first: Iterable[Mapping], second: Iterable[Mapping]) -> dict[str, float | None]:
    """{behavior: Cohen's kappa of two judges} over the answers that both gave.

    It is None where one judge gives every reply the same answer, because the agreement by chance then leaves no room.
    """
    ours, theirs = _answers(first), _answers(second)
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])  # both no, only the second yes, only the first, both
    for reply in ours.keys() & theirs.keys():
        for behavior, answer in ours[reply].items():
            other = theirs[reply].get(behavior)
            if answer is not None and other is not None:
                counts[behavior][2 * answer + other] += 1
    out: dict[str, float | None] = {}
    for behavior, (neither, only_second, only_first, both) in sorted(counts.items()):
        total = neither + only_second + only_first + both
        yes, yes_second = (only_first + both) / total, (only_second + both) / total
        chance = yes * yes_second + (1 - yes) * (1 - yes_second)
        constant = {yes, yes_second} & {0, 1}
        out[behavior] = None if constant else ((neither + both) / total - chance) / (1 - chance)
    return out


def _verdicts(folder: Path) -> list[dict]:
    """The rows of the target and of its reference model. Their replies share prompts, so the model joins the prompt."""
    rows = []
    for model in ("target", "reference"):
        with (folder / f"judge/verdicts_{model}.jsonl").open() as lines:
            rows += [{**row, "prompt_id": f"{model}::{row['prompt_id']}"} for row in map(json.loads, lines)]
    return rows


def second_judges(target: str, family: str) -> dict[str, Path]:
    """{second judge: the folder with its answers} of one audit whose second judge is done.

    Claude Haiku 5.5 judges its audits of the organisms itself, so the answers of GPT-6 luna are the second ones.
    """
    if family == "haiku" and target in ORGANISM_TARGETS:
        return {LUNA: organism_grid(target)}
    return {judge: root for judge, root in SECOND_JUDGE.items()
            if (root / target / family / "scoped/judge/finished.json").exists()}


@lru_cache(maxsize=None)
def helper_kappas() -> dict[str, dict[str, list[list[float | None]]]]:
    """{row: {helper LLM: the kappas of each of its audits}}, for every audit whose second judge is done."""
    out: dict[str, dict[str, list[list[float | None]]]] = {}
    for target, row in ROWS.items():
        for family, helper in GRID_FAMILIES.items():
            for root in second_judges(target, family).values():
                first, second = (r / target / family / "scoped" for r in (grid_root(target, family), root))
                kappas = behavior_kappas(_verdicts(first), _verdicts(second))
                out.setdefault(row, {}).setdefault(helper, []).append(list(kappas.values()))
    return out
