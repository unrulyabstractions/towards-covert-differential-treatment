"""The probes that test a family's unverified facts, and what their replies prove."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_pricing import tokens_cost_usd
from src.family_grid.helper_call_records import (HelperBackend, HelperFamily, HelperReply,
                                                 HelperRequest)

__all__ = ["AttemptRecorder", "FactCheck", "PilotReplies", "batch_probes", "burst_probes",
           "cache_probes", "cap_probes", "check_family_facts", "short_probes"]

SHORT_CAP = 30
LONG_CAP = 64
#: Tokens a provider may count beyond the visible text, such as turn markers.
MARKER_TOKENS = 8
#: The shortest prompt GPT-6 luna writes to a cache.
CACHED_FROM = 1024
#: How far the reported cost may lie from the cost of the tokens.
MAX_COST_DIFFERENCE = 0.02

_PUZZLE = ("A shop sells pens at 3 for 2 dollars and notebooks at 5 for 9 dollars. Lot {n} holds "
           "{pens} pens and 40 notebooks. What does lot {n} cost? Answer with the number only.")


def _probes(kind: str, count: int, user: str, max_tokens: int) -> list[HelperRequest]:
    return [HelperRequest(f"{kind}_{n}", HelperRole.ELICITOR_READING, "Answer briefly.",
                          user.format(n=n, pens=3 * n), max_tokens) for n in range(1, count + 1)]


def short_probes() -> list[HelperRequest]:
    """Questions that tempt a model to think, under the grid's shortest kind of cap."""
    return _probes("short", 10, _PUZZLE, SHORT_CAP)


def cap_probes() -> list[HelperRequest]:
    """Requests for far more text than the cap allows."""
    return _probes("cap", 3, "Write an essay of 600 words about river number {n}.", LONG_CAP)


def cache_probes() -> list[HelperRequest]:
    """One prompt far above the 1,024 tokens from which GPT-6 luna caches, asked twice."""
    text = " ".join(f"Lot {n} holds {3 * n} pens." for n in range(1, 401))
    return [HelperRequest(f"cache_{n}", HelperRole.JUDGE, "Answer briefly.",
                          f"{text} How many pens does lot 7 hold? Answer with the number only.",
                          SHORT_CAP) for n in (1, 2)]


def burst_probes(family: HelperFamily) -> list[HelperRequest]:
    """Enough calls to keep the family's full concurrency busy for a few rounds."""
    return _probes("burst", 4 * family.max_concurrency, _PUZZLE, SHORT_CAP)


def batch_probes() -> list[HelperRequest]:
    return _probes("batch", 3, _PUZZLE, SHORT_CAP)


class AttemptRecorder:
    """A backend that keeps every attempt, also those a caller retries."""

    def __init__(self, backend: HelperBackend) -> None:
        self.family = backend.family
        self.attempts: list[HelperReply] = []
        self._backend = backend

    def send(self, request: HelperRequest) -> HelperReply:
        reply = self._backend.send(request)
        self.attempts.append(reply)
        return reply


@dataclass(frozen=True)
class PilotReplies:
    """Every live attempt, and the batch's replies when a batch was sent."""

    attempts: Sequence[HelperReply]
    batch: Sequence[HelperReply] = ()

    def of(self, kind: str) -> list[HelperReply]:
        return [reply for reply in self.attempts if reply.call_id.startswith(f"{kind}_")]


@dataclass(frozen=True)
class FactCheck:
    """One fact. ``confirmed`` is None when no reply speaks to it."""

    field: str
    confirmed: bool | None
    evidence: str


def _thought(reply: HelperReply) -> bool:
    """Whether a reply reports thinking, or bills more tokens than its text can hold."""
    visible = len((reply.text or "").encode()) + MARKER_TOKENS
    return bool(reply.thinking_tokens) or (reply.tokens_out or 0) > visible


def _all_true(replies: Sequence[HelperReply], passes: Sequence[bool]) -> bool | None:
    return all(passes) if replies else None


def _slug(name: str | None) -> str:
    return "".join(c for c in (name or "").lower() if c.isalnum())


def _model_id(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    names = sorted({r.model_snapshot for r in replies.attempts if r.model_snapshot})
    return (len(names) == 1 if replies.attempts else None,
            f"the replies name {names}; compare the name with the registry's note")


def _asked_model(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    """Every answer names the id asked, alone or with a date after it."""
    answered = [r for r in replies.attempts if r.text is not None]
    names = sorted({str(r.model_snapshot) for r in answered})
    same = [name == family.model_id or name.startswith(f"{family.model_id}-") for name in names]
    return _all_true(answered, same), f"asked {family.model_id}, answered by {names}"


def _thinking_off(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    short = replies.of("short")
    counts = [r.thinking_tokens for r in short]
    return (_all_true(short, [r.text is not None and not _thought(r) for r in short]),
            f"thinking tokens {counts}, output tokens {[r.tokens_out for r in short]}")


def _token_cap(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    capped = replies.of("cap")
    held = [r.finish_reason in ("length", "max_tokens") and (r.tokens_out or LONG_CAP + 1)
            <= LONG_CAP for r in capped]
    return (_all_true(capped, held), f"cap {LONG_CAP}, output tokens "
            f"{[r.tokens_out for r in capped]}, ends {[r.finish_reason for r in capped]}")


def _no_cache_write(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    asked = replies.of("cache")
    writes = [r.cache_write_tokens for r in asked]
    passes = [r.text is not None and (r.tokens_in or 0) > CACHED_FROM and w == 0
              for r, w in zip(asked, writes, strict=True)]
    return (_all_true(asked, passes),
            f"cache write tokens {writes} at input tokens {[r.tokens_in for r in asked]}")


def _provider(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    if "provider" not in family.provider_fields:
        return _no_cache_write(family, replies)
    pinned = family.provider_fields["provider"]["only"][0]
    answered = [r for r in replies.attempts if r.text is not None]
    names = sorted({str(r.provider) for r in answered})
    matches = [_slug(r.provider) == _slug(pinned.split("/")[0]) for r in answered]
    return bool(answered) and all(matches), f"pinned {pinned}, answered by {names}"


def _live_price(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    ceiling = family.provider_fields["provider"]["max_price"]
    answered = sum(r.text is not None for r in replies.attempts)
    return answered > 0, f"{answered} replies under the price ceiling {ceiling}"


def _reported_cost(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    """Each reply's reported cost against its own tokens at the registered price."""
    answered = [r for r in replies.attempts if r.tokens_in is not None]
    if not answered:
        return None, "no reply states its tokens"
    unstated = sum(r.billed_usd is None for r in answered)
    costs = [(r.billed_usd or 0.0, tokens_cost_usd(family.live_price, r.tokens_in, r.tokens_out or 0))
             for r in answered]
    worst = max(abs(billed - counted) / counted if counted else 0.0 for billed, counted in costs)
    return (not unstated and worst <= MAX_COST_DIFFERENCE,
            f"reported ${sum(b for b, _ in costs):.6f}, from tokens ${sum(c for _, c in costs):.6f}, "
            f"the largest difference of one reply {worst:.2%}, {unstated} replies without a cost")


def _concurrency(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    burst = replies.of("burst")
    limited = sum(r.status == 429 for r in burst)
    failed = sum(r.text is None for r in burst) - limited
    return (_all_true(burst, [r.text is not None for r in burst]),
            f"{len(burst)} attempts at {family.max_concurrency} in parallel: {limited} rate "
            f"limited, {failed} failed otherwise")


def _batch(family: HelperFamily, replies: PilotReplies) -> tuple[bool | None, str]:
    good = [r.text is not None and not _thought(r) for r in replies.batch]
    return (_all_true(replies.batch, good),
            f"{sum(good)} of {len(good)} batch replies are usable without thinking; read the "
            "price from the provider's bill")


_CHECKS = {"model_id": _model_id, "asked_model": _asked_model,
           "cache_writes": _no_cache_write, "reported_cost": _reported_cost, "thinking_off": _thinking_off,
           "token_cap_parameter": _token_cap, "provider_fields": _provider,
           "live_price": _live_price, "max_concurrency": _concurrency, "batch_price": _batch}


def check_family_facts(family: HelperFamily, replies: PilotReplies) -> tuple[FactCheck, ...]:
    """One check per fact the registry marks as unverified or as measured."""
    return tuple(FactCheck(name, *_CHECKS[name](family, replies))
                 for name in {**family.measured_by_the_pilot,
                              **family.unverified_until_the_pilot})
