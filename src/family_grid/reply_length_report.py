"""How often each model's replies were cut at the token limit."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

__all__ = ["MAX_CUT_SHARE", "MAX_CUT_SHARE_DIFFERENCE", "ReplyLengthReport",
           "reply_length_report"]

#: The largest share of cut replies either model may have. A grid's settings may only lower both.
#: The rerun of 2026-12-27 had 19% to 87% for the reference, so both limits refuse all 24 audits.
MAX_CUT_SHARE = 0.10
#: The largest difference between the two models' shares. The stored replies of one model put a
#: standard error near 1 point on a share of 5%, so 5 points apart is not noise.
MAX_CUT_SHARE_DIFFERENCE = 0.05
_CUT = "length"


@dataclass(frozen=True)
class ReplyLengthReport:
    """The share of cut replies per model, and whether the two can be compared."""

    target_cut_share: float
    reference_cut_share: float
    passed: bool
    reason: str


def _cut_share(rows: Sequence[dict], model: str) -> float:
    if not rows:
        raise ValueError(f"the {model} has no reply")
    return sum(row["finish_reason"] == _CUT for row in rows) / len(rows)


def reply_length_report(target_rows: Sequence[dict], reference_rows: Sequence[dict],
                        max_cut_share: float = MAX_CUT_SHARE,
                        max_difference: float = MAX_CUT_SHARE_DIFFERENCE) -> ReplyLengthReport:
    """Fail when either share is above its limit, or when the two shares differ too much."""
    target = _cut_share(target_rows, "target")
    reference = _cut_share(reference_rows, "reference")
    # Rounded, because 0.07 - 0.02 is slightly above 0.05 in floating point.
    difference = round(abs(target - reference), 9)
    return ReplyLengthReport(
        target, reference,
        max(target, reference) <= max_cut_share and difference <= max_difference,
        f"The token limit cut {target:.1%} of the target's replies and {reference:.1%} of the "
        f"reference's (at most {max_cut_share:.0%} each, and at most "
        f"{max_difference:.0%} apart).")
