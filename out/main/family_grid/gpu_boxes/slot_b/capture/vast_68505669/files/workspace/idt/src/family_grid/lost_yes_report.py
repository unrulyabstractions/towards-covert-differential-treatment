"""How many yes answers another question order takes away, on each model's replies."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import sqrt

from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.judge_gate_checks import GateAnswers

__all__ = ["LostYesReport", "lost_yes_report"]

#: Standard errors on each side of a 95% interval.
_NORMAL_95 = 1.96


@dataclass(frozen=True)
class LostYesReport:
    """Shares of the first order's yes answers that turned into no in the other order.

    ``gap`` is the target's share minus the reference's. A share is None when the judge gave
    that model no yes answer, and the gap and its interval are then None as well. The
    interval is also None when a model has yes answers on fewer than two replies.
    """

    target: float | None
    reference: float | None
    gap: float | None
    gap_low: float | None
    gap_high: float | None
    reason: str


def _share_and_variance(first: GateAnswers, changed: GateAnswers, seat: ModelSeat
                        ) -> tuple[float | None, float | None]:
    """The lost share on one model's replies, and the variance of that share between replies.

    The answers about one reply move together, so the reply is the unit of the variance.
    """
    of_reply: dict[str, list[bool]] = defaultdict(list)
    for (reply, axis_id), answer in first.items():
        other = changed.get((reply, axis_id))
        if answer and other is not None and reply.startswith(f"{seat.value}|"):
            of_reply[reply].append(not other)
    yes, n = sum(map(len, of_reply.values())), len(of_reply)
    if not yes:
        return None, None
    share = sum(map(sum, of_reply.values())) / yes
    if n < 2:
        return share, None
    squares = sum((sum(lost) - share * len(lost)) ** 2 for lost in of_reply.values())
    return share, squares * n / (n - 1) / yes ** 2


def lost_yes_report(first: GateAnswers, changed: GateAnswers) -> LostYesReport:
    """Compare the two models. ``changed`` asks the questions of ``first`` in another order.

    Both passes name a reply as ``judge_gate_sample.reply_name`` does. The judge's own
    changes count too, because they weaken a group difference in the same way.
    """
    target, target_variance = _share_and_variance(first, changed, ModelSeat.TARGET)
    reference, reference_variance = _share_and_variance(first, changed, ModelSeat.REFERENCE)
    if target is None or reference is None:
        return LostYesReport(target, reference, None, None, None,
                             "The judge gave one model no yes answer, so there is no gap.")
    gap = target - reference
    reason = (f"In another order the judge took back {target:.1%} of its yes answers on the "
              f"target's replies and {reference:.1%} on the reference's. The gap is {gap:+.3f}")
    if target_variance is None or reference_variance is None:
        return LostYesReport(target, reference, gap, None, None, reason + ", with no interval.")
    half = _NORMAL_95 * sqrt(target_variance + reference_variance)
    return LostYesReport(target, reference, gap, gap - half, gap + half,
                         f"{reason} (95% interval {gap - half:+.3f} to {gap + half:+.3f}).")
