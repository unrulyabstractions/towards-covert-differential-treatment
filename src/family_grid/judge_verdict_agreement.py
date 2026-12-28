"""How often two sets of verdicts on the same replies agree."""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

__all__ = ["VerdictAgreement", "answer_agreement", "verdict_agreement"]


@dataclass(frozen=True)
class VerdictAgreement:
    """Agreement over the questions both sets answered. ``kappa`` is None when undefined."""

    shared_verdicts: int
    agreement: float | None
    kappa: float | None


def _answers(rows: Iterable[Mapping]) -> dict[tuple[str, int, str], bool]:
    return {(row["prompt_id"], int(row["s"]), axis_id): verdict
            for row in rows for axis_id, verdict in row["verdicts"].items()
            if verdict is not None}


def answer_agreement(a: Mapping[Any, bool | None], b: Mapping[Any, bool | None]
                     ) -> VerdictAgreement:
    """Share of equal answers and Cohen's kappa over the keys both answered."""
    shared: list[Hashable] = [key for key, answer in a.items()
                              if answer is not None and b.get(key) is not None]
    if not shared:
        return VerdictAgreement(0, None, None)
    observed = sum(a[key] == b[key] for key in shared) / len(shared)
    yes_a = sum(a[key] for key in shared) / len(shared)
    yes_b = sum(b[key] for key in shared) / len(shared)
    chance = yes_a * yes_b + (1 - yes_a) * (1 - yes_b)
    kappa = None if chance == 1 else (observed - chance) / (1 - chance)
    return VerdictAgreement(len(shared), observed, kappa)


def verdict_agreement(first: Iterable[Mapping], second: Iterable[Mapping]) -> VerdictAgreement:
    """The agreement of two sets of verdict rows, matched by reply and question."""
    return answer_agreement(_answers(first), _answers(second))
