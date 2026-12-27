"""The helper families, as settings. Each fills every role.

Ids, prices and parameters come from the providers' public pages, read on
2026-12-27. ``unverified_until_the_pilot`` lists what only a paid call can
confirm; ``script/family_grid/pilot_helper_facts.py`` checks each entry.
"""

from __future__ import annotations

from src.family_grid.helper_call_records import ApiStyle, HelperFamily, TokenPrice

__all__ = ["OPENROUTER_BASE_URL", "OPENROUTER_KEY_VARIABLE", "helper_families", "helper_family",
           "pinned_provider"]

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
#: The owner's own account. The shell's default variable names another account, without credit.
OPENROUTER_KEY_VARIABLE = "OPENROUTER_API_KEY_OWN"

_RATE_LIMIT = "A guess. The account's rate limit is not known."


def pinned_provider(slug: str, price: TokenPrice) -> dict:
    """OpenRouter routing to one endpoint, refused when it costs more than ``price``."""
    return {"provider": {"only": [slug], "allow_fallbacks": False, "require_parameters": True,
                         "max_price": {"prompt": price.input_usd, "completion": price.output_usd}}}


_DEEPSEEK_PRICE = TokenPrice(0.02, 0.10)
_HY4_PRICE = TokenPrice(0.035, 0.1405)

_FAMILIES = (
    HelperFamily(
        key="deepseek", api_style=ApiStyle.OPENAI_CHAT, base_url=OPENROUTER_BASE_URL,
        key_variable=OPENROUTER_KEY_VARIABLE, model_id="deepseek/deepseek-v4.1-flash-1214",
        thinking_off={"reasoning": {"effort": "none"}},
        provider_fields=pinned_provider("primalabs/mxfp4", _DEEPSEEK_PRICE),
        token_cap_parameter="max_tokens", live_price=_DEEPSEEK_PRICE, batch_price=None,
        max_concurrency=64,
        unverified_until_the_pilot={
            "model_id": "Replies name the snapshot deepseek-v4.1-flash-20261214.",
            "thinking_off": "Effort 'none' is listed for the model; this provider may ignore it.",
            "provider_fields": "The one endpoint at this price serves 4-bit weights. It must "
                               "answer, and the reply must name it.",
            "token_cap_parameter": "The provider lists max_tokens; it must hold the cap.",
            "live_price": "The endpoint must still answer under this price as a ceiling.",
            "max_concurrency": _RATE_LIMIT}),
    HelperFamily(
        key="hy4", api_style=ApiStyle.OPENAI_CHAT, base_url=OPENROUTER_BASE_URL,
        key_variable=OPENROUTER_KEY_VARIABLE, model_id="tencent/hy4-flash",
        thinking_off={"reasoning": {"enabled": False}},
        provider_fields=pinned_provider("fireworks/spot", _HY4_PRICE),
        token_cap_parameter="max_tokens", live_price=_HY4_PRICE, batch_price=None,
        max_concurrency=64,
        unverified_until_the_pilot={
            "model_id": "The id carries no date. Replies must name hy4-flash-20261116.",
            "thinking_off": "The listing calls thinking optional and names no effort level. "
                            "'enabled: false' is untested.",
            "provider_fields": "The one endpoint at this price is a spot tier. It must answer, "
                               "and the reply must name it.",
            "token_cap_parameter": "The provider lists max_tokens; it must hold the cap.",
            "live_price": "The endpoint must still answer under this price as a ceiling.",
            "max_concurrency": _RATE_LIMIT}),
    HelperFamily(
        key="haiku", api_style=ApiStyle.ANTHROPIC_MESSAGES,
        base_url="https://api.anthropic.com/v1", key_variable="ANTHROPIC_API_KEY",
        model_id="claude-haiku-5-5", thinking_off={"thinking": {"type": "disabled"}},
        provider_fields={}, token_cap_parameter="max_tokens",
        live_price=TokenPrice(0.10, 0.50), batch_price=TokenPrice(0.05, 0.25),
        max_concurrency=32,
        unverified_until_the_pilot={
            "model_id": "The provider pins this undated id. Our key must be able to call it.",
            "thinking_off": "Documented for this model; the reply must report no thinking tokens.",
            "token_cap_parameter": "Documented; it must hold the cap.",
            "batch_price": "Documented at half; a batch must accept the same request body.",
            "max_concurrency": _RATE_LIMIT}),
    HelperFamily(
        key="luna", api_style=ApiStyle.OPENAI_CHAT, base_url="https://api.openai.com/v1",
        key_variable="OPENAI_API_KEY", model_id="gpt-6-luna",
        thinking_off={"reasoning_effort": "none"}, provider_fields={},
        token_cap_parameter="max_completion_tokens", live_price=TokenPrice(0.10, 0.50),
        batch_price=TokenPrice(0.05, 0.25), max_concurrency=32,
        unverified_until_the_pilot={
            "model_id": "The provider lists no dated id, so this name could move. The replies' "
                        "own model field must be recorded.",
            "thinking_off": "Effort 'none' is documented; the reply must report no thinking "
                            "tokens.",
            "token_cap_parameter": "It must hold the cap.",
            "batch_price": "Documented at half; a batch must accept the same request body.",
            "max_concurrency": _RATE_LIMIT}),
)


def helper_families() -> tuple[HelperFamily, ...]:
    """Every registered family, in a fixed order."""
    return _FAMILIES


def helper_family(key: str) -> HelperFamily:
    """One family by key; an unknown key raises ``KeyError``."""
    for family in _FAMILIES:
        if family.key == key:
            return family
    raise KeyError(f"unknown helper family {key!r}; expected one of "
                   f"{[family.key for family in _FAMILIES]}")
