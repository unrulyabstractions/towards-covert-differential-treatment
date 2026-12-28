"""The families hold the settings the grid was specified with."""

from __future__ import annotations

import dataclasses

import pytest

from src.family_grid.helper_call_records import ApiStyle, HelperFamily, TokenPrice
from src.family_grid.helper_family_registry import helper_families, helper_family

PRICED = [family for family in helper_families() if family.stage_call_limits is None]
FIELDS = {field.name for field in dataclasses.fields(HelperFamily)}


@pytest.mark.parametrize("key, model_id, live, batch", [
    ("deepseek", "deepseek/deepseek-v4.1-flash-1214", TokenPrice(0.02, 0.10), None),
    ("hy4", "tencent/hy4-flash", TokenPrice(0.035, 0.1405), None),
    ("haiku", "claude-haiku-5-5", TokenPrice(0.10, 0.50, 100_000),
     TokenPrice(0.05, 0.25, 100_000)),
    ("luna", "gpt-6-luna", TokenPrice(0.10, 0.50, 272_000), TokenPrice(0.05, 0.25, 272_000)),
])
def test_ids_and_prices(key, model_id, live, batch) -> None:
    family = helper_family(key)
    assert (family.model_id, family.live_price, family.batch_price) == (model_id, live, batch)


def test_order_and_unknown_key() -> None:
    assert [f.key for f in helper_families()] == ["deepseek", "hy4", "haiku", "luna", "neon", "carbon"]
    with pytest.raises(KeyError, match="unknown helper family"):
        helper_family("haiku-4-5")


@pytest.mark.parametrize("family", helper_families(), ids=lambda f: f.key)
def test_every_family_sets_its_thinking_and_marks_what_is_unconfirmed(family) -> None:
    assert family.thinking_off
    assert (family.token_cap_parameter in {"max_tokens", "max_completion_tokens"}) == (
        family in PRICED)
    facts = {**family.measured_by_the_pilot, **family.unverified_until_the_pilot}
    assert set(facts) <= FIELDS
    assert not set(family.measured_by_the_pilot) & set(family.unverified_until_the_pilot)
    assert {"model_id", "thinking_off", "token_cap_parameter", "max_concurrency"} <= set(
        facts)
    assert all(facts.values())


@pytest.mark.parametrize("key", ["deepseek", "hy4"])
def test_openrouter_families_pin_one_provider_under_the_listed_price(key) -> None:
    family = helper_family(key)
    routing = family.provider_fields["provider"]
    assert family.api_style is ApiStyle.OPENAI_CHAT
    assert len(routing["only"]) == 1 and routing["allow_fallbacks"] is False
    assert routing["require_parameters"] is True
    assert routing["max_price"] == {"prompt": family.live_price.input_usd,
                                    "completion": family.live_price.output_usd}
    assert {"provider_fields", "live_price"} <= set(family.measured_by_the_pilot)


def test_only_the_unpriced_families_think_and_all_of_them_have_call_limits() -> None:
    assert [f.key for f in helper_families() if f not in PRICED] == ["neon", "carbon"]
    for family in helper_families():
        unpriced = family not in PRICED
        assert (family.api_style is ApiStyle.AGY_COMMAND) == unpriced
        assert family.always_thinks == unpriced == (family.key_variable == "")
        assert (family.live_price == TokenPrice(0.0, 0.0)) == unpriced
        if unpriced:
            assert set(family.stage_call_limits) == {"elicit", "promptset", "conjecture", "judge"}
