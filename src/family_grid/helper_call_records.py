"""One helper call, the family that answers it, and the ledger that pays for it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from src.family_grid.audit_level_records import HelperRole

__all__ = ["ApiStyle", "CallLimitReached", "CapHeldElsewhere", "CapReached", "HelperBackend",
           "HelperCaller", "HelperDeclined", "HelperFamily", "HelperQuotaReached", "HelperReply",
           "HelperRequest", "SpendLedger", "StageCapMissing", "TokenPrice"]


class CapReached(RuntimeError):
    """The next call could pass a dollar cap, so it was not sent."""


class CapHeldElsewhere(CapReached):
    """Money that other stages hold fills the run's cap. It can come free without a new cap."""


class CallLimitReached(CapReached):
    """A stage sent as many calls as it may, so the next one was not sent."""


class HelperQuotaReached(RuntimeError):
    """The account's quota is used up. The same command goes on once it has come back."""


class HelperDeclined(RuntimeError):
    """The provider's safety filter declined a text. The stage stops and never sends it again."""


class StageCapMissing(RuntimeError):
    """A stage asked to spend without a dollar cap."""


class ApiStyle(StrEnum):
    """The request format a route accepts."""

    OPENAI_CHAT = "openai_chat"
    ANTHROPIC_MESSAGES = "anthropic_messages"
    #: No request body: one process of the ``agy`` command line tool per call.
    AGY_COMMAND = "agy_command"
    #: One process of the ``claude`` command line tool per call, on the owner's subscription.
    CLAUDE_COMMAND = "claude_command"


@dataclass(frozen=True)
class TokenPrice:
    """US dollars per million tokens."""

    input_usd: float
    output_usd: float
    #: The longest prompt at this price, in tokens. A longer one costs more.
    largest_prompt_tokens: int | None = None


@dataclass(frozen=True)
class HelperFamily:
    """One model that fills every helper role."""

    key: str
    api_style: ApiStyle
    base_url: str
    #: The environment variable read at call time. The key itself is never stored.
    #: Empty for a route that signs in by itself.
    key_variable: str
    #: The exact dated id, never an alias.
    model_id: str
    #: Request-body fields that switch thinking off, and that pin the provider. A family that
    #: cannot switch it off names its lowest level here and sets ``always_thinks``.
    thinking_off: Mapping[str, Any]
    provider_fields: Mapping[str, Any]
    token_cap_parameter: str
    live_price: TokenPrice
    #: None when the family has no batch API.
    batch_price: TokenPrice | None
    max_concurrency: int
    #: Field name to what a paid pilot must confirm about it.
    unverified_until_the_pilot: Mapping[str, str] = field(default_factory=dict)
    #: Field name to what a paid pilot showed about it.
    measured_by_the_pilot: Mapping[str, str] = field(default_factory=dict)
    #: The chat role that carries the system text. The Messages API has its own field for it.
    instruction_role: str = "system"
    #: The model thinks before every answer, and no setting stops it.
    always_thinks: bool = False
    #: Output tokens a call may use for thinking, on top of its own cap. The thinking of a model that
    #: always thinks counts toward the cap, and a short cap would end before the answer begins.
    thinking_room: int = 0
    #: Calls one stage may send, by the stage's name, on a route that bills no dollars. A stage
    #: that is not named may send ``OTHER_STAGE_CALLS``. None on a route that a price caps.
    stage_call_limits: Mapping[str, int] | None = None
    #: Calls in flight that a run climbs to one after the other, up to ``max_concurrency``. Empty:
    #: ``max_concurrency`` from the start.
    call_steps: tuple[int, ...] = ()

    @property
    def thinking_is_off(self) -> bool:
        """Whether a reply that bills thinking tokens breaks this family's settings."""
        return bool(self.thinking_off) and not self.always_thinks


@dataclass(frozen=True)
class HelperRequest:
    """One call. ``call_id`` is unique within a stage and stable across resumes."""

    call_id: str
    role: HelperRole
    system: str
    user: str
    max_tokens: int


#: What Claude's safety filter says in place of an answer.
_DECLINED_WORDS = ("anthropic.com/legal/aup", "safeguards flagged", "content filtering policy")


@dataclass(frozen=True)
class HelperReply:
    """One answer. ``text`` is None when the call failed; ``error`` then says why."""

    call_id: str
    text: str | None
    tokens_in: int | None = None
    tokens_out: int | None = None
    thinking_tokens: int | None = None
    finish_reason: str | None = None
    #: The dated model and the provider the response names.
    model_snapshot: str | None = None
    provider: str | None = None
    status: int | None = None
    error: str | None = None
    #: Input tokens the provider read from its cache, and the dollars it says it billed.
    cached_tokens: int | None = None
    billed_usd: float | None = None
    #: Input tokens written to a cache, which cost more than plain input.
    cache_write_tokens: int | None = None
    #: No connection could be opened, so no byte of the request left this machine.
    never_sent: bool = False
    #: The body of an HTTP 200 was cut short or was not a JSON object.
    unreadable_body: bool = False
    #: ``status`` is an error code from inside the body of an HTTP 200, so the call may be billed.
    error_in_body: bool = False

    @property
    def declined(self) -> bool:
        """The provider's safety filter declined the text. That is an answer, and it is final."""
        return self.text is None and any(words in (self.error or "") for words in _DECLINED_WORDS)

    @property
    def lost(self) -> bool:
        """The provider gave no answer: no connection, a timeout, a cut reply or its own error.

        A rate limit is none of these. An empty or refused answer is the model's own.
        """
        return self.text is None and not self.declined and (
            self.never_sent or self.unreadable_body or self.status is None
            or self.status == 408 or self.status >= 500)


class HelperBackend(Protocol):
    """One attempt at one call. It returns a failure as a reply; it never retries or prices."""

    family: HelperFamily

    def send(self, request: HelperRequest) -> HelperReply: ...


class HelperCaller(Protocol):
    """What a stage calls, live or through a batch API.

    It is bound to one family, one stage and that stage's cap. ``ask_all`` returns
    one reply per request, in order. Each raw reply is on disk before it is
    returned, and an answered ``call_id`` is never paid for twice.
    """

    def ask_all(self, requests: Sequence[HelperRequest]) -> list[HelperReply]: ...


class SpendLedger(Protocol):
    """The one record of every paid call. Safe to share across threads."""

    def open_stage(self, stage_id: str, cap_usd: float | None) -> None:
        """Raise ``StageCapMissing`` unless the cap is a positive number."""

    def reserve(self, stage_id: str, call_id: str, bound_usd: float) -> str:
        """Hold a call's largest possible cost; raise ``CapReached`` past either cap."""

    def settle(self, reservation: str, usd: float, **usage: Any) -> None:
        """Replace the held amount by the cost the token counts give."""

    def spent_usd(self, stage_id: str | None = None) -> float:
        """Settled plus held dollars, of one stage or of the whole run."""
