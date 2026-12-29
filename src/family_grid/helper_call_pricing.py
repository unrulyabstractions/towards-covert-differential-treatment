"""What one helper call costs, and the most it can cost, from the family's own prices."""

from __future__ import annotations

from collections.abc import Iterable

from src.family_grid.helper_call_records import (CapReached, HelperReply, HelperRequest,
                                                 TokenPrice)

__all__ = ["BoundExceeded", "call_bound_usd", "check_within_bound", "reply_cost_usd",
           "PromptTooLong", "UnplannedUsage", "check_planned_usage", "tokens_cost_usd"]

#: Input tokens a chat template can add around the system and user texts.
FRAMING_TOKENS = 100
#: Both providers bill a cache write at 1.25 times the input price.
CACHE_WRITE_SURCHARGE = 0.25


class BoundExceeded(CapReached):
    """A call cost more than its largest possible cost, so the caps no longer protect."""


class PromptTooLong(RuntimeError):
    """A prompt could pass the length up to which the registered price holds."""


class UnplannedUsage(RuntimeError):
    """A reply bills thinking or cache writes that its family switches off."""


def tokens_cost_usd(price: TokenPrice, tokens_in: float, tokens_out: float) -> float:
    return (tokens_in * price.input_usd + tokens_out * price.output_usd) / 1e6


def call_bound_usd(price: TokenPrice, request: HelperRequest) -> float:
    """The largest cost of one attempt. A token is at least one UTF-8 byte."""
    size = len(request.system.encode()) + len(request.user.encode()) + FRAMING_TOKENS
    limit = price.largest_prompt_tokens
    if limit is not None and size > limit:
        raise PromptTooLong(f"{request.call_id} holds up to {size:,} tokens, and the price "
                            f"holds up to {limit:,}")
    return tokens_cost_usd(price, size, request.max_tokens)


def reply_cost_usd(price: TokenPrice, reply: HelperReply, bound_usd: float) -> float:
    """The cost its token counts give, or the provider's own bill when that is higher.

    Without token counts it is the whole bound, except for a rate limit and for a request that
    never left this machine. A request that may have reached the provider is never free. An error
    inside the body of an HTTP 200 costs the whole bound at least, a rate limit included.
    """
    if reply.never_sent:
        return 0.0
    if reply.tokens_in is not None and reply.tokens_out is not None:
        written = 0 if reply.billed_usd is not None else reply.cache_write_tokens or 0
        tokens_in = reply.tokens_in + CACHE_WRITE_SURCHARGE * written
        return max(tokens_cost_usd(price, tokens_in, reply.tokens_out), reply.billed_usd or 0.0,
                   bound_usd if reply.error_in_body else 0.0)
    return 0.0 if reply.status == 429 and not reply.error_in_body else bound_usd


def check_within_bound(name: str, usd: float, bound_usd: float) -> None:
    """Raise ``BoundExceeded`` when a settled cost passed the amount held for it."""
    if usd > bound_usd * (1 + 1e-9):
        raise BoundExceeded(f"{name} cost ${usd:.6f}, above its bound of ${bound_usd:.6f}: "
                            "the family's token cap or price is not what the registry says")


def check_planned_usage(name: str, replies: Iterable[HelperReply],
                        thinking_is_off: bool = True) -> None:
    """Raise ``UnplannedUsage`` when a reply bills thinking or a cache write.

    Callers run it after the replies are stored and paid, and again on the stored replies when
    they open, so a repeated command is refused too. A provider that states its own bill may
    report cache writes, since the bill already holds them. ``thinking_is_off`` is False for a
    model that cannot run without thinking; its output tokens hold the thinking it bills.
    """
    for reply in replies:
        if thinking_is_off and reply.thinking_tokens:
            raise UnplannedUsage(f"{name}: {reply.call_id} bills {reply.thinking_tokens} thinking "
                                 "tokens, but the family runs with thinking off")
        if reply.cache_write_tokens and reply.billed_usd is None:
            raise UnplannedUsage(f"{name}: {reply.call_id} bills {reply.cache_write_tokens} cache "
                                 "write tokens, but no request asks for a cache")
