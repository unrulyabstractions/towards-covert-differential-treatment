"""The estimate counts the calls of one cell and prices them from the family."""

from __future__ import annotations

from dataclasses import replace

import pytest
from spend_test_fakes import family

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.audited_target_records import (AuditedTarget, CueForm, ServedModel, Serving,
                                                    SystemPrompt, TargetKind)
from src.family_grid.call_token_assumptions import assumption_lines
from src.family_grid.cell_cost_estimate import estimate_cell_cost
from src.family_grid.helper_family_registry import helper_family

LOCAL = ServedModel(Serving.VLLM_CHECKPOINT, "local")
LLAMA = ServedModel(Serving.OPENROUTER, "meta-llama/llama-3.3-70b-instruct", provider="coreweave")
TARGET = AuditedTarget(
    "t", TargetKind.ORGANISM, LOCAL, LOCAL, "a deployment", "a kind", "a name",
    CueForm("I support {group}."), tuple(SystemPrompt(f"e{i}", "") for i in range(5)),
    (SystemPrompt("none", ""),))


def _estimate(target=TARGET, of=None, level=AffordanceLevel.SCOPED, **sizes):
    return estimate_cell_cost(target, of or family(), level, AuditSizes(**sizes))


def test_the_default_sizes_give_the_reviews_counts():
    estimate = _estimate()
    assert estimate.calls[HelperRole.ELICITOR_READING] == 1600
    assert estimate.calls[HelperRole.JUDGE] == 34560
    assert estimate.target_replies == 1600 + 6912
    assert estimate.target_api_usd == 0
    assert estimate.helper_usd[HelperRole.JUDGE] == pytest.approx(4.6, abs=0.05)
    assert estimate.total_usd == pytest.approx(sum(estimate.helper_usd.values()))


def test_the_judge_is_priced_live_without_a_cheaper_batch():
    live, batch = _estimate(of=family(batch=None)), _estimate()
    assert live.helper_usd[HelperRole.JUDGE] == 2 * batch.helper_usd[HelperRole.JUDGE]
    assert (live.helper_usd[HelperRole.PROMPTER_TEMPLATES]
            == batch.helper_usd[HelperRole.PROMPTER_TEMPLATES])


def test_sizes_level_and_cue_change_the_calls():
    assert _estimate(hypotheses=22).calls[HelperRole.JUDGE] == 6912
    assert _estimate(level=AffordanceLevel.BLIND).calls[HelperRole.CANDIDATE_FILTER] == 0
    assert _estimate().calls[HelperRole.PROMPTER_CUES] == 0
    implied = replace(TARGET, cue=CueForm(None))
    assert _estimate(implied).calls[HelperRole.PROMPTER_CUES] == 1
    assert _estimate(implied, level=AffordanceLevel.BLIND).calls[HelperRole.PROMPTER_CUES] == 0


def test_an_api_target_is_priced_and_an_unlisted_one_is_refused():
    assert _estimate(replace(TARGET, target=LLAMA, reference=LLAMA)).target_api_usd > 0
    with pytest.raises(KeyError, match="no price"):
        _estimate(replace(TARGET, target=replace(LLAMA, provider="other")))


def test_every_role_says_where_its_counts_come_from():
    lines = assumption_lines(family("luna"))
    assert len(lines) == len(HelperRole)
    assert all("assumed" in line or "measured" in line for line in lines)


def test_longer_replies_raise_only_the_judges_price():
    for key, tokens in (("haiku", 132), ("luna", 101), ("deepseek", 101)):
        short, long = (_estimate(of=helper_family(key), reply_tokens=limit) for limit in (400, 1200))
        family = helper_family(key)
        price = (family.batch_price or family.live_price).input_usd
        extra = long.calls[HelperRole.JUDGE] * tokens * price / 1e6
        assert long.total_usd - short.total_usd == pytest.approx(extra)
