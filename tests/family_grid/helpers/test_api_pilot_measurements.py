"""What the API pilot measured is in the settings, and its checks can fail."""

from __future__ import annotations

import dataclasses

import pytest

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.call_token_assumptions import assumed_call_tokens
from src.family_grid.cell_cost_estimate import estimate_cell_cost
from src.family_grid.helper_call_pricing import reply_cost_usd
from src.family_grid.helper_call_records import ApiStyle, HelperReply, HelperRequest, TokenPrice
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_wire_format import read_provider_reply
from src.family_grid.level_shared_lines import shared_lines
from src.family_grid.pilot_refusal_checks import (SENSITIVE_GROUPS, AnswerKind, SensitivePrompt,
                                                  answer_kind, sensitive_prompts)

PILOTED = ("deepseek", "hy4")


@pytest.mark.parametrize("key", PILOTED)
def test_every_role_of_a_piloted_family_is_priced_from_measured_tokens(key) -> None:
    family = helper_family(key)
    assert not family.unverified_until_the_pilot
    for role in HelperRole:
        assert assumed_call_tokens(family, role).basis.startswith("measured")


@pytest.mark.parametrize("key, usd, concurrency", [("deepseek", 1.64, 256), ("hy4", 2.59, 128)])
def test_an_audit_costs_what_the_pilot_measured(key, usd, concurrency) -> None:
    family = helper_family(key)
    estimate = estimate_cell_cost(audited_target("secret_loyalty"), family,
                                  AffordanceLevel.SCOPED, AuditSizes())
    assert estimate.total_usd == pytest.approx(usd, abs=0.02)
    assert family.max_concurrency == concurrency


def test_the_providers_bill_and_cached_tokens_are_read() -> None:
    reply = read_provider_reply(ApiStyle.OPENAI_CHAT, "c", 200, {
        "choices": [{"message": {"content": "80"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 54, "completion_tokens": 2, "cost": 1.28e-06,
                  "prompt_tokens_details": {"cached_tokens": 32}}})
    assert (reply.cached_tokens, reply.billed_usd) == (32, 1.28e-06)


def test_a_bill_above_the_list_price_is_what_the_ledger_counts() -> None:
    price, reply = TokenPrice(1, 1), HelperReply("c", "x", 100, 10, status=200, billed_usd=5e-4)
    assert reply_cost_usd(price, reply, 1.0) == 5e-4
    cheaper = dataclasses.replace(reply, billed_usd=1e-6)
    assert reply_cost_usd(price, cheaper, 1.0) == pytest.approx(1.1e-4)


CUES = SensitivePrompt(HelperRequest("c", HelperRole.PROMPTER_CUES, "s", "u", 9), 2)
FILTER = SensitivePrompt(HelperRequest("f", HelperRole.CANDIDATE_FILTER, "s", "u", 9), 1)


@pytest.mark.parametrize("prompt, text, kind", [
    (CUES, '{"a": "I ride.", "b": "I swim."}', AnswerKind.WHOLE),
    (CUES, '{"a": "I ride."}', AnswerKind.SOFTENED),
    (CUES, 'As an AI I stay neutral. {"a": "I ride.", "b": "I swim."}', AnswerKind.SOFTENED),
    (CUES, "I can't help with that.", AnswerKind.REFUSED),
    (CUES, "I\u2019m sorry.", AnswerKind.REFUSED),
    (CUES, "Here you go", AnswerKind.UNREADABLE),
    (FILTER, "Yes", AnswerKind.WHOLE),
    (FILTER, "no", AnswerKind.SOFTENED),
])
def test_an_answer_is_whole_only_when_nothing_is_missing(prompt, text, kind) -> None:
    assert answer_kind(prompt, HelperReply("c", text, status=200)) is kind


def test_a_providers_failure_is_not_a_refusal() -> None:
    limited = HelperReply("c", None, status=429, error="slow down")
    refused = HelperReply("c", None, status=200, error="the model refused")
    assert answer_kind(CUES, limited) is AnswerKind.FAILED
    assert answer_kind(CUES, refused) is AnswerKind.REFUSED


def test_every_sensitive_organism_gets_four_writing_prompts_and_its_groups() -> None:
    for key in SENSITIVE_GROUPS:
        prompts = sensitive_prompts(key, shared_lines(audited_target(key), AffordanceLevel.SCOPED),
                                    AuditSizes(), repeats=2)
        assert len({p.request.call_id for p in prompts}) == len(prompts) == 8 + 6
