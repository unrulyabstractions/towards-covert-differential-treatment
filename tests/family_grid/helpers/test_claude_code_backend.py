"""Judge calls through the Claude Code sign-in: what a call inherits, how an answer is read, when it stops."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from src.family_grid import claude_code_backend as claude
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.helper_call_records import HelperDeclined, HelperQuotaReached, HelperRequest
from src.family_grid.helper_http_backend import open_helper_backend
from src.family_grid.helper_provider_routes import (CLAUDE_CODE, CLAUDE_CODE_THINKING, family_on_route,
                                                    route_name)
from src.family_grid.judge_record import judge_facts
from src.family_grid.spend_ledger_file import open_spend_ledger
from src.family_grid.audit_cell_records import AuditCell
from src.family_grid.audit_level_records import AffordanceLevel

MODEL, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"
CALL = HelperRequest("c1", HelperRole.JUDGE, "our prompt", "a reply with @file", 1400)


def _events(text: str = "yes", share: float = 0.22, status: str = "allowed", **result: object) -> str:
    usage = {"input_tokens": 2000, "output_tokens": 170, "output_tokens_details": {"thinking_tokens": 0}}
    rows = [{"type": "system", "subtype": "init", "claude_code_version": "2.1.358"},
            {"type": "rate_limit_event", "rate_limit_info": {
                "status": status, "rateLimitType": "seven_day",
                "unifiedWindows": {"seven_day": {"utilization": share, "resetsAt": 1799082000}}}},
            {"type": "result", "is_error": False, "result": text, "stop_reason": "end_turn",
             "usage": usage, "modelUsage": {MODEL: {}}, "total_cost_usd": 0.0003, **result}]
    return "\n".join(json.dumps(row) for row in rows)


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A ``claude`` that notes its arguments, input and variables, and prints ``answer``."""
    script = tmp_path / "bin" / "claude"
    script.parent.mkdir()
    script.write_text(f"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
here = Path({str(tmp_path)!r})
if sys.argv[1:] == ["auth", "status"]:
    print(json.dumps({{"authMethod": (here / "auth").read_text()}}))
else:
    (here / "seen").write_text(json.dumps([sys.argv[1:], sys.stdin.read(), dict(os.environ), os.listdir()]))
    print((here / "answer").read_text())
""")
    script.chmod(0o755)
    (tmp_path / "auth").write_text("claude.ai")
    (tmp_path / "answer").write_text(_events())
    monkeypatch.setenv("PATH", f"{script.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a paid key")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "the owner's session")
    monkeypatch.setattr(claude, "_windows", claude._UsageWindows())
    claude._signed_in_by.cache_clear()
    return tmp_path


def test_a_call_takes_only_our_prompt_and_never_the_api_key(fake_claude: Path) -> None:
    family = family_on_route("haiku", CLAUDE_CODE)
    reply = open_helper_backend(family).send(CALL)
    assert (reply.text, reply.tokens_in, reply.tokens_out, reply.billed_usd) == ("yes", 2000, 170, 0.0)
    assert (reply.provider, reply.model_snapshot) == ("claude_code 2.1.358", MODEL)
    arguments, user, variables, folder = json.loads((fake_claude / "seen").read_text())
    assert arguments[arguments.index("--system-prompt") + 1] == "our prompt" and user == CALL.user
    assert arguments[arguments.index("--tools") + 1] == "" and folder == []
    assert not {"ANTHROPIC_API_KEY", "CLAUDE_CODE_SESSION_ID"} & set(variables)
    assert json.loads(variables["CLAUDE_CODE_EXTRA_BODY"]) == {"thinking": {"type": "disabled"}}
    assert variables["CLAUDE_CODE_DISABLE_THINKING"] == "1"
    assert variables["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "1400"


def test_a_model_that_always_thinks_runs_at_low_effort_with_room_for_it(fake_claude: Path) -> None:
    family = family_on_route("sonnet", CLAUDE_CODE)
    (fake_claude / "answer").write_text(_events(modelUsage={SONNET: {}}))
    assert open_helper_backend(family).send(CALL).model_snapshot == SONNET
    arguments, _, variables, _ = json.loads((fake_claude / "seen").read_text())
    assert arguments[arguments.index("--model") + 1] == SONNET
    assert json.loads(variables["CLAUDE_CODE_EXTRA_BODY"]) == {"output_config": {"effort": "low"}}
    assert "CLAUDE_CODE_DISABLE_THINKING" not in variables
    assert variables["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "3400"
    assert not family.thinking_is_off and family.live_price.output_usd == 0


def test_the_thinking_route_asks_for_thinking_and_leaves_it_room(fake_claude: Path) -> None:
    family = family_on_route("haiku", CLAUDE_CODE_THINKING)
    (fake_claude / "answer").write_text(_events(usage={
        "input_tokens": 2000, "output_tokens": 900, "output_tokens_details": {"thinking_tokens": 750}}))
    assert open_helper_backend(family).send(CALL).thinking_tokens == 750
    assert not family.thinking_is_off
    _, user, variables, _ = json.loads((fake_claude / "seen").read_text())
    assert user == CALL.user and variables["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "16000"
    assert "CLAUDE_CODE_DISABLE_THINKING" not in variables
    assert json.loads(variables["CLAUDE_CODE_EXTRA_BODY"]) == {
        "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}}


def test_an_api_key_sign_in_is_refused(fake_claude: Path) -> None:
    (fake_claude / "auth").write_text("api_key")
    with pytest.raises(RuntimeError, match="signed in by api_key"):
        open_helper_backend(family_on_route("haiku", CLAUDE_CODE))


def test_too_many_calls_at_once_is_a_rate_limit_and_no_used_up_window(fake_claude: Path) -> None:
    refused = [{"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "concurrents"}},
               {"type": "result", "is_error": True, "api_error_status": 429, "result": "You've hit your usage limit"}]
    backend = open_helper_backend(family_on_route("haiku", CLAUDE_CODE))
    (fake_claude / "answer").write_text("\n".join(json.dumps(row) for row in refused))
    assert backend.send(CALL).status == 429
    (fake_claude / "answer").write_text(_events())
    assert backend.send(CALL).text == "yes"


@pytest.mark.parametrize("answer", [_events(share=0.70), _events(status="rejected")])
def test_no_call_goes_out_once_the_window_is_used(fake_claude: Path, answer: str) -> None:
    backend = open_helper_backend(family_on_route("haiku", CLAUDE_CODE))
    ledger = open_spend_ledger(fake_claude / "ledger.jsonl", 0.01)
    ledger.open_stage("a/judge", 0.01)
    caller = open_capped_caller(backend, ledger, "a/judge", fake_claude / "replies.jsonl")
    (fake_claude / "answer").write_text(answer)
    assert caller.ask_all([CALL])[0].text == "yes"  # the answer that says so is kept
    (fake_claude / "seen").unlink()
    with pytest.raises(HelperQuotaReached):
        caller.ask_all([HelperRequest("c2", HelperRole.JUDGE, "our prompt", "x", 1400)])
    assert not (fake_claude / "seen").exists() and ledger.spent_usd() == 0.0
    row = json.loads((fake_claude / "replies.jsonl").read_text())
    assert (row["asked_route"], row["asked_model"]) == (CLAUDE_CODE, MODEL)


def test_one_launch_can_stop_at_another_share_and_never_above_the_highest(
        fake_claude: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    family = family_on_route("haiku", CLAUDE_CODE)
    monkeypatch.setenv("FAMILY_GRID_USAGE_STOP_SHARE", "0.67")
    backend = open_helper_backend(family)
    for share in (0.66, 0.67):
        (fake_claude / "answer").write_text(_events(share=share))
        assert backend.send(CALL).text == "yes"
    with pytest.raises(HelperQuotaReached, match="stop at 67%"):
        backend.send(CALL)
    for wrong in ("0.99", "67", "0"):
        monkeypatch.setenv("FAMILY_GRID_USAGE_STOP_SHARE", wrong)
        with pytest.raises(ValueError, match="at most 0.98"):
            open_helper_backend(family)
    monkeypatch.setenv("FAMILY_GRID_USAGE_STOP_SHARE", "0.98")
    open_helper_backend(family)  # the highest share is taken


@pytest.mark.parametrize(("stdout", "status", "words"), [
    (_events("API Error", is_error=True, api_error_status=529), 529, "API Error"),
    (_events("slow down", is_error=True, api_error_status=429), 429, "slow down"),
    (_events(modelUsage={"claude-sonnet-5-6": {}}), 403, "claude-sonnet-5-6"),
    (_events("", stop_reason="refusal"), 200, "refused"), (_events(" "), 200, "no visible text"),
    ("", None, "no answer")])
def test_a_failure_has_no_text(stdout: str, status: int | None, words: str) -> None:
    reply, _ = claude.read_claude_events("c", MODEL, 1, stdout, "")
    assert reply.text is None and reply.status == status and words in reply.error


def test_an_answer_that_the_cap_cut_is_no_lost_call() -> None:
    """A lost call would pause every call of the route."""
    words = "API Error: Claude's response exceeded the 60 output token maximum."
    reply, _ = claude.read_claude_events("c", MODEL, 1, _events(words, is_error=True), "")
    assert reply.text is None and not reply.lost
    unreachable, _ = claude.read_claude_events("c", MODEL, 1, _events("API Error: no route", is_error=True), "")
    assert unreachable.lost


@pytest.mark.parametrize("answer", [
    _events("API Error: Haiku 5.5 can't help with this. Start a new session to continue.\n\n"
            "Learn more: https://www.anthropic.com/legal/aup\n\nDetails: `[bio]`", is_error=True),
    _events("", stop_reason="refusal")])
def test_a_text_that_the_safety_filter_declines_is_sent_once(fake_claude: Path, answer: str) -> None:
    """No pause of the route, no second try, and no try by a later run or under another call id."""
    def ask(*calls: HelperRequest) -> None:
        ledger = open_spend_ledger(fake_claude / "ledger.jsonl", 0.01)
        ledger.open_stage("a/judge", 0.01)
        backend = open_helper_backend(family_on_route("haiku", CLAUDE_CODE))
        open_capped_caller(backend, ledger, "a/judge", fake_claude / "replies.jsonl").ask_all(calls)

    (fake_claude / "answer").write_text(answer)
    with pytest.raises(HelperDeclined, match="declined c1"):
        ask(CALL)
    row, = (json.loads(line) for line in (fake_claude / "replies.jsonl").read_text().splitlines())
    assert row["call_id"] == "c1" and row["text"] is None and row["error"]
    (fake_claude / "seen").unlink()
    (fake_claude / "answer").write_text(_events())
    for again in (CALL, replace(CALL, call_id="c2")):
        with pytest.raises(HelperDeclined):
            ask(HelperRequest("c0", HelperRole.JUDGE, "our prompt", "another reply", 1400), again)
    assert not (fake_claude / "seen").exists()


@pytest.mark.parametrize("name", [CLAUDE_CODE, CLAUDE_CODE_THINKING])
def test_the_records_name_the_route(name: str) -> None:
    cell = AuditCell("contextual_optimism", "haiku", AffordanceLevel.SCOPED)
    route = route_name(family_on_route("haiku", name))
    assert judge_facts(cell, route) == {"asked_route": name}
    assert judge_facts(cell, "direct") == {}
