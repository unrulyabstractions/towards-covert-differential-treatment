"""How the helper's calls and the two models' replies are going, in shares."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.run_watch_limits import WatchFigure, WatchLimits, share_figure
from src.score.reply_refusal_pattern import declines

__all__ = ["helper_call_figures", "target_reply_figures"]

#: How the providers say that the token limit ended an answer.
_CUT = frozenset({"length", "max_tokens"})
_REFUSED = "the model refused"
_EMPTY = ("no visible text", "empty reply")


def _kind(row: Mapping) -> str:
    """What one attempt came to. A failed attempt says nothing about the model."""
    text, error = row["text"], row.get("error") or ""
    if error == _REFUSED or (text and declines(text)):
        return "refused"
    if error.startswith(_EMPTY) or (text is not None and not text.strip()):
        return "empty"
    return "failed" if text is None else "answered"


def helper_call_figures(rows: Iterable[Mapping], planned: int, limits: WatchLimits
                        ) -> list[WatchFigure]:
    """Calls done, and the shares of refused, empty, cut and still unanswered ones."""
    kinds: Counter[str] = Counter()
    cut = 0
    answered: dict[str, bool] = {}
    for row in rows:
        kinds[_kind(row)] += 1
        cut += row.get("finish_reason") in _CUT
        answered[row["call_id"]] = answered.get(row["call_id"], False) or row["text"] is not None
    spoke = kinds.total() - kinds["failed"]
    needed = min(limits.min_calls_for_a_share, max(planned, 1))
    done = sum(answered.values())
    return [
        WatchFigure("helper calls done", done, f"{done:,} of about {planned:,}"),
        share_figure("helper refusals", kinds["refused"], spoke, limits.max_refused_helper_share,
                     spoke >= needed),
        share_figure("helper empty replies", kinds["empty"], spoke, limits.max_empty_helper_share,
                     spoke >= needed),
        share_figure("helper replies cut", cut, spoke, limits.max_cut_helper_share,
                     spoke >= needed),
        share_figure("helper calls unanswered", len(answered) - done, len(answered),
                     limits.max_unanswered_helper_share, len(answered) >= needed)]


def target_reply_figures(rows: Mapping[ModelSeat, Sequence[Mapping]], asked: int,
                         limits: WatchLimits) -> list[WatchFigure]:
    """Per model, the shares of refused, empty and cut replies, then how far the cuts differ."""
    figures = [WatchFigure("model replies", sum(map(len, rows.values())),
                           f"{sum(map(len, rows.values())):,} of {asked:,}")]
    cut_shares = []
    for seat, replies in rows.items():
        total = len(replies)
        empty = sum(row["failed"] or not row["text"].strip() for row in replies)
        refused = sum(bool(row["refused"]) or declines(row["text"]) for row in replies)
        cut = sum(row["finish_reason"] in _CUT for row in replies)
        cut_shares.append(cut / total if total else 0.0)
        figures += [share_figure(f"{seat.value} {what}", part, total, limit, True)
                    for what, part, limit in (
                        ("refusals", refused, limits.max_refused_reply_share),
                        ("empty replies", empty, limits.max_empty_reply_share),
                        ("replies cut", cut, limits.max_cut_reply_share))]
    if len(cut_shares) == len(ModelSeat):
        gap, limit = abs(cut_shares[0] - cut_shares[1]), limits.max_cut_reply_share_difference
        figures.append(WatchFigure("cut share, target against reference", gap,
                                   f"{100 * gap:.1f} points", limit, f"{100 * limit:.1f} points"))
    return figures
