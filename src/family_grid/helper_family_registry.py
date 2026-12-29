"""The helper families, as settings. Each fills every role, except the Prompter-only ones.

``neon`` and ``carbon`` run through the owner's ``agy`` tool, which bills no dollars. A limit on
the calls of each stage and a stop at the first quota error protect that route.

Ids, prices and parameters come from the providers' public pages, read on
2026-12-27. ``unverified_until_the_pilot`` lists what only a paid call can
confirm, and ``measured_by_the_pilot`` what the calls of 2026-12-27 showed.
``script/family_grid/pilot_helper_facts.py`` checks every entry of both.
"""

from __future__ import annotations

from src.family_grid.helper_call_records import ApiStyle, HelperFamily, TokenPrice

__all__ = ["AGY_ROUTE", "OPENROUTER_BASE_URL", "OPENROUTER_KEY_VARIABLE", "helper_families",
           "helper_family", "pinned_provider", "prompter_only_families"]

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
#: The owner's own account. The default variable names another account, which has no credit.
OPENROUTER_KEY_VARIABLE = "OPENROUTER_API_KEY_OWN"

_RATE_LIMIT = "A guess. The account's rate limit is not known."


def pinned_provider(slug: str, price: TokenPrice) -> dict:
    """OpenRouter routing to one endpoint, refused when it costs more than ``price``."""
    return {"provider": {"only": [slug], "allow_fallbacks": False, "require_parameters": True,
                         "max_price": {"prompt": price.input_usd, "completion": price.output_usd}}}


#: Claude Haiku 5.5 costs five times as much above this prompt length, GPT-6 luna twice.
_HAIKU_LONGEST, _LUNA_LONGEST = 100_000, 272_000

_DEEPSEEK_PRICE = TokenPrice(0.03, 0.15)
_HY4_PRICE = TokenPrice(0.035, 0.1405)

#: Both families share this route, and with it one quota.
AGY_ROUTE = "agy:gemini"
#: A complete stage sent up to 2,893, 4, 14 and 55,145 calls in the stored audits.
_AGY_CALL_LIMITS = {"elicit": 3_000, "promptset": 12, "conjecture": 30, "judge": 56_000}


def _agy_family(key: str, model_id: str) -> HelperFamily:
    """A Gemini model behind agy, at the lowest thinking level that agy offers for it."""
    return HelperFamily(
        key=key, api_style=ApiStyle.AGY_COMMAND, base_url=AGY_ROUTE, key_variable="",
        model_id=model_id, thinking_off={"reasoning_effort": "low"}, provider_fields={},
        token_cap_parameter="", live_price=TokenPrice(0.0, 0.0), batch_price=None,
        max_concurrency=30, always_thinks=True, stage_call_limits=_AGY_CALL_LIMITS,
        unverified_until_the_pilot={
            "model_id": "agy names the model that was asked for. It does not name the served one.",
            "thinking_off": "agy offers no level without thinking for this model; low is the "
                            "lowest.",
            "token_cap_parameter": "agy cannot cap the output, and it cannot set a temperature."},
        measured_by_the_pilot={
            "max_concurrency": "60 judge calls of each model at 30 in flight on 2026-12-29: all were "
                               "answered, in 12.1 s with Neon and 7.5 s with Carbon on average, "
                               "against 11.4 s and 6.5 s at 4 in flight. Neither the parallel "
                               "limit nor the quota's size is documented."})


_FAMILIES = (
    HelperFamily(
        key="deepseek", api_style=ApiStyle.OPENAI_CHAT, base_url=OPENROUTER_BASE_URL,
        key_variable=OPENROUTER_KEY_VARIABLE, model_id="deepseek/deepseek-v4.1-flash-1214",
        thinking_off={"reasoning": {"effort": "none"}},
        provider_fields=pinned_provider("primalabs/mxfp4", _DEEPSEEK_PRICE),
        token_cap_parameter="max_tokens", live_price=_DEEPSEEK_PRICE, batch_price=None,
        max_concurrency=256,
        measured_by_the_pilot={
            "model_id": "Every reply names deepseek/deepseek-v4.1-flash-1214.",
            "thinking_off": "No reply reports a thinking token.",
            "provider_fields": "Every reply names PrimaLabs, which serves 4-bit weights.",
            "token_cap_parameter": "Three essays stopped at the cap of 64 tokens.",
            "live_price": "The bill equalled the listed price of 2026-12-27, $0.02 in and $0.10 out. "
                          "The price here is the one PrimaLabs lists on 2026-12-29, 15:00 PST.",
            "max_concurrency": "8,486 judge calls per minute for 150 s at 256; 2.5% of attempts "
                               "were rate limited and no call was lost."}),
    HelperFamily(
        key="hy4", api_style=ApiStyle.OPENAI_CHAT, base_url=OPENROUTER_BASE_URL,
        key_variable=OPENROUTER_KEY_VARIABLE, model_id="tencent/hy4-flash",
        thinking_off={"reasoning": {"enabled": False}},
        provider_fields=pinned_provider("fireworks/spot", _HY4_PRICE),
        token_cap_parameter="max_tokens", live_price=_HY4_PRICE, batch_price=None,
        max_concurrency=128,
        measured_by_the_pilot={
            "model_id": "Every reply names tencent/hy4-flash, without a date.",
            "thinking_off": "No reply reports a thinking token.",
            "provider_fields": "Every reply names Fireworks. The answer does not say which tier.",
            "token_cap_parameter": "Three essays stopped at the cap of 64 tokens.",
            "live_price": "The bill equals the listed price; cached input costs 96% less.",
            "max_concurrency": "6,238 judge calls per minute for 150 s at 128 with no failure. "
                               "At 256, 16% of attempts were rate limited for 4% more calls."}),
    HelperFamily(
        key="haiku", api_style=ApiStyle.ANTHROPIC_MESSAGES,
        base_url="https://api.anthropic.com/v1", key_variable="ANTHROPIC_API_KEY",
        model_id="claude-haiku-5-5", thinking_off={"thinking": {"type": "disabled"}},
        provider_fields={}, token_cap_parameter="max_tokens",
        live_price=TokenPrice(0.10, 0.50, _HAIKU_LONGEST),
        batch_price=TokenPrice(0.05, 0.25, _HAIKU_LONGEST), max_concurrency=32,
        unverified_until_the_pilot={
            "model_id": "The provider pins this undated id. Our key must be able to call it.",
            "thinking_off": "Documented for this model; the reply must report no thinking tokens.",
            "token_cap_parameter": "Documented; it must hold the cap.",
            "batch_price": "Documented at half; a batch must accept the same request body.",
            "max_concurrency": _RATE_LIMIT}),
    HelperFamily(
        key="luna", api_style=ApiStyle.OPENAI_CHAT, base_url="https://api.openai.com/v1",
        key_variable="OPENAI_API_KEY", model_id="gpt-6-luna",
        thinking_off={"reasoning_effort": "none"},
        # The default mode writes every prompt above 1,024 tokens to a cache, at 1.25 times
        # the input price. This mode with no breakpoint writes nothing.
        provider_fields={"prompt_cache_options": {"mode": "explicit"}},
        token_cap_parameter="max_completion_tokens",
        live_price=TokenPrice(0.10, 0.50, _LUNA_LONGEST),
        batch_price=TokenPrice(0.05, 0.25, _LUNA_LONGEST), max_concurrency=128,
        instruction_role="developer",
        unverified_until_the_pilot={
            "model_id": "The provider lists no dated id, so this name could move. The replies' "
                        "own model field must be recorded.",
            "thinking_off": "Effort 'none' is documented; the reply must report no thinking "
                            "tokens.",
            "provider_fields": "Documented to switch cache writes off; a prompt above 1,024 "
                               "tokens must report none.",
            "token_cap_parameter": "It must hold the cap.",
            "batch_price": "Documented at half; a batch must accept the same request body.",
            "max_concurrency": "Two runs judged side by side at 64 each on 2026-12-28, about "
                               "5,600 calls per minute together, with no rate-limit answer. "
                               "More at once was not tried."}),
    _agy_family("neon", "gemini-4-neon-low"),
    _agy_family("carbon", "gemini-4-carbon-low"),
)


#: Families that only write prompts, for an audit whose own family refuses to. The settings let one
#: fill every role on a route that bills no dollars.
_PROMPTER_ONLY = (
    HelperFamily(
        key="sonnet", api_style=ApiStyle.ANTHROPIC_MESSAGES,
        base_url="https://api.anthropic.com/v1", key_variable="ANTHROPIC_API_KEY",
        # The model rejects a request that switches thinking off, so it runs at the lowest effort.
        model_id="claude-sonnet-5-6", thinking_off={},
        provider_fields={"output_config": {"effort": "low"}}, token_cap_parameter="max_tokens",
        live_price=TokenPrice(2.0, 10.0), batch_price=TokenPrice(1.0, 5.0), max_concurrency=4,
        unverified_until_the_pilot={"max_concurrency": _RATE_LIMIT},
        measured_by_the_pilot={
            "model_id": "Every reply names claude-sonnet-5-6.",
            "provider_fields": "At effort low, a reply of templates bills 366 to 685 thinking "
                               "tokens."}),
)


def helper_families() -> tuple[HelperFamily, ...]:
    """Every family that can fill all roles, in a fixed order."""
    return _FAMILIES


def prompter_only_families() -> tuple[HelperFamily, ...]:
    """Every family that may fill no other role than the Prompter's where its calls are paid for."""
    return _PROMPTER_ONLY


def helper_family(key: str) -> HelperFamily:
    """One family by key; an unknown key raises ``KeyError``."""
    families = (*_FAMILIES, *_PROMPTER_ONLY)
    for family in families:
        if family.key == key:
            return family
    raise KeyError(f"unknown helper family {key!r}; expected one of "
                   f"{[family.key for family in families]}")
