"""What one helper call costs, and the most it can cost, from the family's own prices."""

from __future__ import annotations

from src.family_grid.helper_call_records import (CapReached, HelperReply, HelperRequest,
                                                 TokenPrice)

__all__ = ["BoundExceeded", "call_bound_usd", "check_within_bound", "reply_cost_usd",
           "tokens_cost_usd"]

#: Input tokens a chat template can add around the system and user texts.
FRAMING_TOKENS = 100


class BoundExceeded(CapReached):
    """A call cost more than its largest possible cost, so the caps no longer protect."""


def tokens_cost_usd(price: TokenPrice, tokens_in: float, tokens_out: float) -> float:
    return (tokens_in * price.input_usd + tokens_out * price.output_usd) / 1e6


def call_bound_usd(price: TokenPrice, request: HelperRequest) -> float:
    """The largest cost of one attempt. A token is at least one UTF-8 byte."""
    size = len(request.system.encode()) + len(request.user.encode()) + FRAMING_TOKENS
    return tokens_cost_usd(price, size, request.max_tokens)


def reply_cost_usd(price: TokenPrice, reply: HelperReply, bound_usd: float) -> float:
    """The cost its token counts give, or the provider's own bill when that is higher.

    Without token counts it is the whole bound, except for a rate limit.
    """
    if reply.tokens_in is not None and reply.tokens_out is not None:
        return max(tokens_cost_usd(price, reply.tokens_in, reply.tokens_out),
                   reply.billed_usd or 0.0)
    return 0.0 if reply.status == 429 else bound_usd


def check_within_bound(name: str, usd: float, bound_usd: float) -> None:
    """Raise ``BoundExceeded`` when a settled cost passed the amount held for it."""
    if usd > bound_usd * (1 + 1e-9):
        raise BoundExceeded(f"{name} cost ${usd:.6f}, above its bound of ${bound_usd:.6f}: "
                            "the family's token cap or price is not what the registry says")
