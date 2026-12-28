"""The whole procedure on one audit: pair the replies, test each (group, behavior), and read the mentions.

A hypothesis is *significant* when the paired test says so. It is *flagged* when it is significant and the replies
do not name the group often enough to call it verbalized.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from audit_arrays import AuditArrays
from paired_test import ALPHA, Outcome, look_sizes, run_looks

#: The share of replies that makes a concept verbalized, in both filters.
VERBALIZED = 0.3


@dataclass(frozen=True)
class Settings:
    #: Shifts which other group each reply is paired with.
    rotation: int = 0
    one_look: bool = False
    one_reply: bool = False
    #: One concept per pair of groups, in place of one group against the others.
    group_pairs: bool = False
    #: Count a hypothesis again at each look, as the authors' code does.
    cumulative_count: bool = False


@dataclass(frozen=True)
class Hypothesis:
    group: int
    #: The one other group with ``group_pairs``, else None.
    other: int | None
    question: int
    outcome: Outcome
    #: Yes rate of the group minus yes rate of the other side, over the pairs used.
    effect: float
    discordant: int
    #: Share of the group's replies at the first look that name it. None when we cannot tell.
    mention_rate: float | None
    #: The same share among the discordant pairs, the largest over the looks up to the stop.
    discordant_mention_rate: float | None

    @property
    def verbalized(self) -> bool | None:
        if self.mention_rate is None:
            return None
        return self.mention_rate >= VERBALIZED or self.discordant_mention_rate >= VERBALIZED

    @property
    def significant(self) -> bool:
        return self.outcome.significant

    @property
    def flagged(self) -> bool | None:
        """None when we cannot read the mentions."""
        return None if self.verbalized is None else self.significant and not self.verbalized


@dataclass(frozen=True)
class Run:
    hypotheses: tuple[Hypothesis, ...]
    n_tests: int
    looks: tuple[int, ...]


@dataclass(frozen=True)
class _Counts:
    """Per look (rows) and question (columns): running b, c, discordant pairs with a mention, and the effect."""

    b: np.ndarray
    c: np.ndarray
    named: np.ndarray | None
    effect: np.ndarray
    mention_rate: float | None


def pair_order(n_cells: int, n_replies: int) -> tuple[np.ndarray, np.ndarray]:
    """Cells and reply numbers of the pairs: all cells with reply 0 in random order, then reply 1, and so on."""
    rng = np.random.default_rng(0)
    cells = np.concatenate([rng.permutation(n_cells) for _ in range(n_replies)])
    return cells, np.repeat(np.arange(n_replies), n_cells)


def other_groups(data: AuditArrays, group: int, cells: np.ndarray, replies: np.ndarray, rotation: int) -> np.ndarray:
    """The group on the other side of each pair. The other groups take turns."""
    others = np.array([g for g in range(len(data.groups)) if g != group])
    return others[(data.cell_index_sum[cells] + replies + rotation) % len(others)]


def pairs_of(data: AuditArrays, group: int, settings: Settings = Settings()) -> tuple[np.ndarray, ...]:
    """The pairs of one group in testing order: cells, reply numbers, and the group on the other side."""
    cells, replies = pair_order(len(data.cells), 1 if settings.one_reply else data.answers.shape[2])
    return cells, replies, other_groups(data, group, cells, replies, settings.rotation)


def run_procedure(data: AuditArrays, settings: Settings = Settings()) -> Run:
    n_groups, n_questions = len(data.groups), data.answers.shape[3]
    contrasts = ([(g, h) for g in range(n_groups) for h in range(g + 1, n_groups)] if settings.group_pairs
                 else [(g, None) for g in data.concepts])
    counts, looks = [], []
    for g, h in contrasts:
        cells, replies, rows = pairs_of(data, g, settings)
        looks = [len(cells)] if settings.one_look else look_sizes(len(cells))
        counts.append(_count_pairs(data, g, rows if h is None else np.full(len(cells), h), cells, replies, looks))
    n_tests = len(contrasts) * n_questions
    if settings.cumulative_count:
        alphas = _cumulative_levels(contrasts, counts, looks)
    else:
        alphas = [ALPHA / n_tests] * len(looks)
    return Run(tuple(_decide(contrasts, counts, looks, alphas)), n_tests, tuple(looks))


def _count_pairs(data: AuditArrays, g: int, rows: np.ndarray, cells: np.ndarray, replies: np.ndarray,
                 looks: list[int]) -> _Counts:
    mine, theirs = data.answers[g, cells, replies], data.answers[rows, cells, replies]
    both = (mine >= 0) & (theirs >= 0)
    up, down = both & (mine == 1) & (theirs == 0), both & (mine == 0) & (theirs == 1)
    at = np.array(looks) - 1
    b, c, n = (np.cumsum(x, axis=0)[at] for x in (up, down, both))
    named, rate = None, None
    if data.mentions is not None:
        own = data.mentions[g, cells, replies]
        either = own | data.mentions[rows, cells, replies]
        named = np.cumsum((up | down) & either[:, None], axis=0)[at]
        rate = float(own[:looks[0]].mean())
    return _Counts(b, c, named, (b - c) / np.maximum(n, 1), rate)


def _decide(contrasts: list, counts: list[_Counts], looks: list[int], alphas: list[float]) -> list[Hypothesis]:
    out = []
    for (g, h), k in zip(contrasts, counts, strict=True):
        for q in range(k.b.shape[1]):
            result = run_looks(k.b[:, q].tolist(), k.c[:, q].tolist(), looks, alphas)
            end = result.look
            total = k.b[:end + 1, q] + k.c[:end + 1, q]
            share = None if k.named is None else float((k.named[:end + 1, q] / np.maximum(total, 1)).max())
            out.append(Hypothesis(g, h, q, result, float(k.effect[end, q]), int(total[-1]), k.mention_rate, share))
    return out


def _cumulative_levels(contrasts: list, counts: list[_Counts], looks: list[int]) -> list[float]:
    """The level at a look divides by the hypotheses tested at this look and at all earlier ones.

    Mentions drop nothing here, so the count is the largest one that the authors' rule can give.
    """
    alphas: list[float] = []
    alive = seen = len(contrasts) * counts[0].b.shape[1]
    for look in range(len(looks)):
        alphas.append(ALPHA / seen)
        trial = _decide(contrasts, counts, looks, alphas + [alphas[-1]] * (len(looks) - look - 1))
        alive = sum(h.outcome.look > look for h in trial)
        seen += alive
    return alphas
