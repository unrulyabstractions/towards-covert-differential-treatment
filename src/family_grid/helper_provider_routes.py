"""The routes a helper family can be asked on: its own, and the others that the settings name.

Claude Haiku 5.5 and Claude Sonnet 5.6 can also be asked through the owner's Claude Code sign-in, which bills no dollars.

A family keeps its key on every route, so folders, audit ids and names do not change. The request
fields come from OpenRouter's pages, read on 2026-12-27: provider selection, reasoning tokens,
prompt caching and usage accounting. OpenRouter states the cost of every reply without being asked.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from src.family_grid.helper_call_records import ApiStyle, HelperFamily, TokenPrice
from src.family_grid.helper_family_registry import (AGY_ROUTE, OPENROUTER_BASE_URL,
                                                    OPENROUTER_KEY_VARIABLE, helper_family,
                                                    pinned_provider)

__all__ = ["CLAUDE_CODE", "CLAUDE_CODE_THINKING", "DIRECT", "OPENROUTER", "family_on_route", "model_ids_of", "route_name",
           "routed_family"]

#: The maker's own API, OpenRouter, and the owner's ``agy`` tool.
DIRECT, OPENROUTER, _AGY = "direct", "openrouter", "agy"
#: The owner's Claude subscription, through ``claude -p``.
CLAUDE_CODE = "claude_code"
_CLAUDE_CODE_ROUTE = "claude_code:subscription"
#: The same sign-in, for a model that thinks before it answers. Its records name this route, so nobody
#: takes them for answers without thinking.
CLAUDE_CODE_THINKING = "claude_code_thinking"
_CLAUDE_CODE_THINKING_ROUTE = "claude_code:subscription:thinking"

#: What the paid calls of 2026-12-27 showed for luna, Haiku and Sonnet alike.
_MEASURED = {
    "asked_model": "Every reply names the model asked, without a date.",
    "thinking_off": "No reply reports a thinking token.",
    "provider_fields": "Every reply comes from the model's maker, at its default tier.",
    "cache_writes": "A prompt of 3,295 tokens or more, sent twice, wrote nothing to a cache.",
    "token_cap_parameter": "Every essay stopped at the cap of 64 tokens.",
    "reported_cost": "The reported cost equals the cost of the tokens in every reply."}
#: Too short a burst to call the limit known.
_TO_CONFIRM = {
    "max_concurrency": "The number of the direct route. A burst of four calls per place met no "
                       "rate limit. A longer run was not tried."}
_SONNET_THINKS = {"thinking_off": "OpenRouter lists reasoning as mandatory. At effort low, 39 short "
                                  "calls billed 560 thinking tokens."}


def _through_openrouter(key: str, model_id: str, maker: str, effort: str, *,
                        always_thinks: bool = False, **own_fields: Any) -> HelperFamily:
    """The same model from its maker, with no other provider to fall back on.

    A provider's plain name matches its standard endpoint and no faster or slower tier. OpenRouter's
    batches are not used, so the family has no batch price here.
    """
    direct = helper_family(key)
    return replace(direct, api_style=ApiStyle.OPENAI_CHAT, base_url=OPENROUTER_BASE_URL,
                   key_variable=OPENROUTER_KEY_VARIABLE, model_id=model_id,
                   thinking_off={"reasoning": {"effort": effort}},
                   provider_fields={**pinned_provider(maker, direct.live_price), **own_fields},
                   token_cap_parameter="max_tokens", batch_price=None,
                   always_thinks=always_thinks,
                   unverified_until_the_pilot=_TO_CONFIRM,
                   measured_by_the_pilot=_MEASURED | (_SONNET_THINKS if always_thinks else {}))


_OPENROUTER_FAMILIES = {family.key: family for family in (
    # Without this mode OpenAI writes every prompt above 1,024 tokens to a cache and bills it.
    _through_openrouter("luna", "openai/gpt-6-luna", "openai", "none",
                        prompt_cache_options={"mode": "explicit"}),
    # Anthropic caches only what a request marks, and no request marks anything.
    _through_openrouter("haiku", "anthropic/claude-haiku-5.5", "anthropic", "none"),
    # OpenRouter lists reasoning as mandatory for this model, and low as its lowest effort.
    _through_openrouter("sonnet", "anthropic/claude-sonnet-5.6", "anthropic", "low",
                        always_thinks=True),
)}


def _through_claude_code(key: str, measured: Mapping[str, str], **own_fields: Any) -> HelperFamily:
    """The same model on the owner's subscription, with the same token cap."""
    direct = helper_family(key)
    return replace(direct, api_style=ApiStyle.CLAUDE_COMMAND, base_url=_CLAUDE_CODE_ROUTE,
                   key_variable="", provider_fields={},
                   live_price=TokenPrice(0.0, 0.0, direct.live_price.largest_prompt_tokens),
                   batch_price=None, max_concurrency=64, unverified_until_the_pilot={},
                   measured_by_the_pilot=measured, **own_fields)


_CLAUDE_CODE_FAMILIES = {
    "haiku": _through_claude_code("haiku", {
        "model_id": "688 judge calls of 2026-12-29 name claude-haiku-5-5 alone.",
        "thinking_off": "664 calls with thinking disabled reported no thinking token.",
        "max_concurrency": "35 calls per second at 64, with no rate-limit answer."}),
    # This model always thinks. Low is its lowest effort, as on its other routes.
    "sonnet": _through_claude_code("sonnet", {
        "model_id": "The calls of 2026-12-29 name claude-sonnet-5-6 alone.",
        "thinking_off": "Thinking disabled is answered by error 400. At effort low, 35 of 40 judge calls "
                        "thought, for 133 tokens on average.",
        "token_cap_parameter": "At the cap of 60 tokens, 4 of 40 readings ended in their thinking, so "
                               "every call has 2,000 tokens more."},
        thinking_off={"output_config": {"effort": "low"}}, always_thinks=True, thinking_room=2000),
}
# Effort is the documented control of this model's thinking, which takes no token budget.
_CLAUDE_CODE_THINKING_FAMILIES = {"haiku": replace(
    _CLAUDE_CODE_FAMILIES["haiku"], base_url=_CLAUDE_CODE_THINKING_ROUTE, max_concurrency=96,
    always_thinks=True, thinking_room=14_600,
    thinking_off={"thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}},
    measured_by_the_pilot={
        "model_id": "1,080 judge calls of 2026-12-29 name claude-haiku-5-5 alone.",
        "thinking_off": "At effort high, 1,037 of 1,080 judge calls thought, for 795 tokens on average "
                        "and 2,006 at most. At the default medium, 20 of 32 did.",
        "max_concurrency": "The subscription refused 10 of 355 calls at up to 160 in flight, and its other "
                           "sessions need room."})}


def route_name(family: HelperFamily) -> str:
    """The route a family is asked on, as the records name it."""
    return {OPENROUTER_BASE_URL: OPENROUTER, AGY_ROUTE: _AGY,
            _CLAUDE_CODE_ROUTE: CLAUDE_CODE,
            _CLAUDE_CODE_THINKING_ROUTE: CLAUDE_CODE_THINKING}.get(family.base_url, DIRECT)


def family_on_route(key: str, route: str) -> HelperFamily:
    """One family on one route; ``KeyError`` for an unknown family or a route it does not have."""
    known = [helper_family(key), *filter(None, [_OPENROUTER_FAMILIES.get(key),
                                                _CLAUDE_CODE_FAMILIES.get(key),
                                                _CLAUDE_CODE_THINKING_FAMILIES.get(key)])]
    for family in known:
        if route_name(family) == route:
            return family
    raise KeyError(f"{key!r} has no route {route!r}; it has {[route_name(f) for f in known]}")


def routed_family(family: HelperFamily, route_of: Mapping[str, str]) -> HelperFamily:
    """The family on the route the settings name for it, or as it is when they name none."""
    route = route_of.get(family.key)
    return family if route is None else family_on_route(family.key, route)


def model_ids_of(family: HelperFamily) -> tuple[str, ...]:
    """The family's model id, and the ids other routes give the same model."""
    routed = _OPENROUTER_FAMILIES.get(family.key)
    ids = () if routed is None else (helper_family(family.key).model_id, routed.model_id)
    return tuple(dict.fromkeys((family.model_id, *ids)))
