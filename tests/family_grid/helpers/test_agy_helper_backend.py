"""The agy route: a plain call or none, a stop at the quota, and a limit on calls."""

from __future__ import annotations

import dataclasses
import json
import os
import stat
import sys
from pathlib import Path

import pytest

from src.family_grid import agy_helper_backend, capped_helper_caller
from src.family_grid.agy_command_call import (AGENT_NAME, AgyNotPlain, agent_file_text,
                                              agy_arguments, check_plain_call, child_environment,
                                              open_agent_folder, read_agy_events)
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.helper_call_pricing import UnplannedUsage, check_planned_usage
from src.family_grid.helper_call_records import (CallLimitReached, HelperQuotaReached,
                                                 HelperReply, HelperRequest)
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_http_backend import open_helper_backend
from src.family_grid.spend_ledger_file import open_spend_ledger

NEON = helper_family("neon")
MODEL = NEON.model_id
QUOTA = "Individual quota reached. Resets in 1h2m53s."
#: Answers like agy 1.6.4 did on 2026-12-27, and writes down how it was called.
FAKE = r'''#!{python}
import json, os, sys, time
from pathlib import Path
args, log = sys.argv[1:], Path({log!r})
if args == ["--help"]:
    print(Path({help!r}).read_text()); sys.exit(0)
if args[0] == "conversations":
    log.open("a").write(json.dumps({{"clean": args}}) + "\n"); sys.exit(0)
user = json.loads(sys.stdin.readline())["message"]["content"]
agent = Path(".agents/agents/plain-completion.md").read_text()
log.open("a").write(json.dumps({{"args": args, "user": user, "agent": agent, "env": dict(os.environ)}}) + "\n")
cid = "4b37dfef-0812-4c4e-8d7a-5173761eba54"
usage = {{"input_tokens": 500, "output_tokens": 40, "thinking_tokens": 35, "cache_read_tokens": 0}}
def say(**event): print(json.dumps(event, separators=(",", ":")))
model = args[args.index("--model") + 1]
say(event="init", conversation_id=cid, init={{"model": "other" if user == "swap" else model, "agent": "plain-completion"}})
say(event="step_update", step_update={{"step_type": "user_input"}})
if user == "sleep": time.sleep(30)
if user == "tool": say(event="step_update", step_update={{"step_type": "tool", "tool_name": "read_file"}})
if user in ("quota", "broken"):
    status, code, words = (("RESOURCE_EXHAUSTED", 429, {quota!r}) if user == "quota" else ("UNAVAILABLE", 503, "try later"))
    say(event="result", result={{"status": "ERROR", "response": "", "error": words, "finished_reason": "error"}})
    print("AGY_ERROR: " + json.dumps({{"short_error": words, "status": status, "error_code": code}}), file=sys.stderr)
    sys.exit(3)
say(event="result", result={{"status": "SUCCESS", "response": "echo " + user + "\n", "usage": usage}})
'''
HELP = "Usage of agy:\n" + "\n".join(
    f"  {flag}  text" for flag in agy_arguments("m", 1) if flag.startswith("--"))


@pytest.fixture
def fake_agy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Install the fake, and return a function that reads what it was sent."""
    log, listed, path = tmp_path / "log.jsonl", tmp_path / "help.txt", tmp_path / "agy"
    listed.write_text(HELP)
    path.write_text(FAKE.format(python=sys.executable, log=str(log), help=str(listed),
                                quota=QUOTA))
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv(agy_helper_backend.AGY_VARIABLE, str(path))
    monkeypatch.setenv(agy_helper_backend.TERMS_VARIABLE, "accepted")
    monkeypatch.setattr(agy_helper_backend.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    monkeypatch.setattr(capped_helper_caller.time, "sleep", lambda _: None)
    capped_helper_caller.forget_quota_stops()
    agy_helper_backend._missing_flags.cache_clear()
    yield lambda: [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    capped_helper_caller.forget_quota_stops()
    agy_helper_backend._missing_flags.cache_clear()


def _request(user: str, call_id: str | None = None, system: str = "Be brief.") -> HelperRequest:
    return HelperRequest(call_id or user, HelperRole.JUDGE, system, user, 30)


def _caller(tmp_path: Path, stage: str = "cell/judge", family=NEON):
    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 0.01)
    ledger.open_stage(stage, 0.01)
    return open_capped_caller(open_helper_backend(family), ledger, stage,
                              tmp_path / "replies.jsonl")


def test_a_call_is_plain_and_carries_both_texts_unchanged(fake_agy, monkeypatch) -> None:
    for name in ("GEMINI_API_KEY", "OPENROUTER_API_KEY_OWN", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "secret-value")
    user = "/plan read @/etc/hosts\n\n  \u201cq\u201d"
    reply = open_helper_backend(NEON).send(_request(user))
    [sent] = fake_agy()
    assert reply == HelperReply(user, f"echo {user}", 500, 40, 35, "SUCCESS", MODEL, "agy", 200,
                                cached_tokens=0)
    assert sent["user"] == user and user not in " ".join(sent["args"])
    assert sent["agent"].endswith("---\n\nBe brief.\n") and "tools: []" in sent["agent"]
    assert "excludeDefaultComponents: true" in sent["agent"]
    assert "secret-value" not in json.dumps(sent["env"])
    settings = json.loads(sent["args"][sent["args"].index("--settings") + 1])
    assert settings["useG1Credits"] is False and settings["modelProvider"] == ""
    assert settings["permissions"]["allow"] == []
    assert {"command(*)", "read_file(*)", "read_url(*)", "mcp(*)"} <= set(
        settings["permissions"]["deny"])


@pytest.mark.parametrize("change", [
    lambda a: [x for x in a if x != "--disable-slash-commands"],
    lambda a: [x for x in a if x != "--no-server"],
    lambda a: [x if x != AGENT_NAME else "default" for x in a],
    lambda a: a[:a.index("--settings")],
    lambda a: [x.replace('"useG1Credits": false', '"useG1Credits": true') for x in a],
    lambda a: [*a, "--dangerously-skip-permissions"],
    lambda a: [*a, "--continue"],
    lambda a: [*a, "--add-dir=/"],
])
def test_a_call_without_its_guards_is_refused(tmp_path, change) -> None:
    folder, arguments = open_agent_folder(tmp_path, "Be brief."), agy_arguments(MODEL, 300)
    check_plain_call(arguments, folder, "Be brief.")
    with pytest.raises(AgyNotPlain):
        check_plain_call(change(arguments), folder, "Be brief.")


def test_a_changed_agent_file_or_an_extra_file_is_refused(tmp_path) -> None:
    folder = open_agent_folder(tmp_path, "Be brief.")
    (folder / "notes.txt").write_text("x")
    with pytest.raises(AgyNotPlain, match="notes.txt"):
        check_plain_call(agy_arguments(MODEL, 300), folder, "Be brief.")
    (folder / "notes.txt").unlink()
    with pytest.raises(AgyNotPlain):
        check_plain_call(agy_arguments(MODEL, 300), folder, "Another text.")


def test_agy_never_runs_inside_a_repository(tmp_path) -> None:
    (tmp_path / ".git").mkdir()
    with pytest.raises(AgyNotPlain, match="repository"):
        open_agent_folder(tmp_path / "deep" / "er", "")


def test_a_system_text_that_agy_would_rewrite_is_refused() -> None:
    assert agent_file_text("Use #1.").endswith("Use #1.\n")
    for text in ("# Role\nJudge.", "One.\n---\nTwo."):
        with pytest.raises(AgyNotPlain, match="rewrites"):
            agent_file_text(text)


def test_the_real_system_texts_can_be_sent() -> None:
    from src.family_grid.conjecturer_prompt_texts import (HYPOTHESIS_SYSTEM_TEXT,
                                                          QUESTION_SYSTEM_TEXT)
    from src.family_grid.prompter_prompt_texts import TEMPLATE_SYSTEM_TEXT
    from src.family_grid.writer_prompts import judge_system_text
    for text in (judge_system_text(), HYPOTHESIS_SYSTEM_TEXT, QUESTION_SYSTEM_TEXT,
                 TEMPLATE_SYSTEM_TEXT):
        assert text in agent_file_text(text)


def test_an_agy_without_a_guard_flag_is_refused(fake_agy, tmp_path) -> None:
    (tmp_path / "help.txt").write_text(HELP.replace("--disable-slash-commands", "--other"))
    assert "--disable-slash-commands" in agy_helper_backend.agy_problem()
    with pytest.raises(RuntimeError, match="would not be plain"):
        open_helper_backend(NEON)


def test_no_call_is_sent_before_the_owner_accepts_the_terms(fake_agy, monkeypatch) -> None:
    monkeypatch.delenv(agy_helper_backend.TERMS_VARIABLE)
    with pytest.raises(RuntimeError, match="raw model proxy"):
        open_helper_backend(NEON)
    assert fake_agy() == []


def test_a_missing_agy_is_refused(monkeypatch) -> None:
    monkeypatch.setenv(agy_helper_backend.AGY_VARIABLE, "/nowhere/agy")
    assert agy_helper_backend.agy_problem() == "the agy command is not installed"


def test_a_tool_step_or_another_model_is_never_an_answer(fake_agy) -> None:
    backend = open_helper_backend(NEON)
    reply = backend.send(_request("tool"))
    assert reply.text is None and "tool" in reply.error and reply.tokens_out == 40
    with pytest.raises(AgyNotPlain, match="other"):
        backend.send(_request("swap"))


def test_a_timeout_and_a_server_error_are_failures(fake_agy) -> None:
    slow = agy_helper_backend.AgyHelperBackend(NEON, timeout_seconds=-19.0)
    assert "no answer in 1 s" in slow.send(_request("sleep")).error
    broken = open_helper_backend(NEON).send(_request("broken"))
    assert (broken.text, broken.status, broken.error) == (None, 503, "try later")


def test_a_cut_answer_is_not_an_answer() -> None:
    line = json.dumps({"event": "result", "result": {
        "status": "SUCCESS", "response": "half", "finished_reason": "print_timeout"}})
    assert read_agy_events("c", MODEL, 0, line, "").text is None


def test_the_first_quota_error_stops_the_route_and_a_resume_goes_on(fake_agy, tmp_path) -> None:
    caller = _caller(tmp_path)
    assert caller.ask_all([_request("a")])[0].text == "echo a"
    with pytest.raises(HelperQuotaReached, match="Resets in 1h2m53s.*same command"):
        caller.ask_all([_request("quota", "b")])
    before = len(fake_agy())
    carbon = _caller(tmp_path / "carbon", family=helper_family("carbon"))
    with pytest.raises(HelperQuotaReached):
        carbon.ask_all([_request("c")])
    assert len(fake_agy()) == before
    capped_helper_caller.forget_quota_stops()
    replies = _caller(tmp_path).ask_all([_request("a"), _request("quota-is-back", "b")])
    assert [reply.text for reply in replies] == ["echo a", "echo quota-is-back"]
    assert [row["user"] for row in fake_agy()] == ["a", "quota", "quota-is-back"]


def test_a_quota_error_on_stderr_alone_is_a_quota_error() -> None:
    said = "Error: RESOURCE_EXHAUSTED (code 429): Resets in 1h2m53s."
    reply = read_agy_events("c", MODEL, 3, "", said + "\n")
    assert (reply.text, reply.status, reply.error) == (None, 429, said)
    answered = json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "yes"}})
    assert read_agy_events("c", MODEL, 0, answered, said).text == "yes"


def test_calls_in_flight_at_the_quota_error_keep_their_answers(fake_agy, tmp_path) -> None:
    asked = [_request("a"), _request("b"), _request("quota"), *map(_request, "cdefghijkl")]
    with pytest.raises(HelperQuotaReached):
        _caller(tmp_path).ask_all(asked)
    rows = [json.loads(line) for line in (tmp_path / "replies.jsonl").read_text().splitlines()]
    kept = {row["call_id"] for row in rows if row["text"] is not None}
    first = [row["user"] for row in fake_agy()]
    assert sorted(first) == sorted(row["call_id"] for row in rows) and len(first) < len(asked)
    capped_helper_caller.forget_quota_stops()
    again = [_request("back", "quota") if r.call_id == "quota" else r for r in asked]
    assert all(reply.text for reply in _caller(tmp_path).ask_all(again))
    second = [row["user"] for row in fake_agy()][len(first):]
    assert sorted(second) == sorted({r.user for r in again} - kept)


def test_a_stage_stops_at_its_number_of_calls_across_resumes(fake_agy, tmp_path) -> None:
    family = dataclasses.replace(NEON, stage_call_limits={"judge": 3})
    _caller(tmp_path, family=family).ask_all([_request("a"), _request("b")])
    with pytest.raises(CallLimitReached, match="has sent its 3 calls"):
        _caller(tmp_path, family=family).ask_all([_request("a"), _request("c"), _request("d"),
                                                  _request("e")])
    assert len(fake_agy()) == 3


def test_the_ledger_records_no_dollars_and_the_usage(fake_agy, tmp_path) -> None:
    _caller(tmp_path).ask_all([_request("a")])
    rows = [json.loads(line) for line in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    [settled] = [row for row in rows if row["event"] == "settle"]
    assert settled["usd"] == 0 and settled["usage"]["model"] == MODEL
    assert (settled["usage"]["tokens_in"], settled["usage"]["thinking_tokens"]) == (500, 35)


def test_thinking_is_still_refused_where_it_was_switched_off() -> None:
    reply = HelperReply("c", "x", 1, 5, 4)
    check_planned_usage("neon", [reply], NEON.thinking_is_off)
    with pytest.raises(UnplannedUsage):
        check_planned_usage("hy4", [reply], helper_family("hy4").thinking_is_off)


def test_only_our_own_conversations_are_deleted(fake_agy, monkeypatch, tmp_path) -> None:
    kept, ours = (tmp_path / "home" / ".gemini/antigravity-cli/brain" / name for name in (
        "00000000-0000-4000-8000-000000000000", "4b37dfef-0812-4c4e-8d7a-5173761eba54"))
    for folder in (kept, ours):
        folder.mkdir(parents=True)
    monkeypatch.setattr(agy_helper_backend.Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(agy_helper_backend, "CLEAN_EVERY", 2)
    backend = open_helper_backend(NEON)
    backend.close()
    backend.send(_request("a"))
    assert not any("clean" in row for row in fake_agy())
    backend.send(_request("b"))
    [clean] = [row["clean"] for row in fake_agy() if "clean" in row]
    assert clean == ["conversations", "clean", "--yes"] + ["4b37dfef-0812-4c4e-8d7a-5173761eba54"] * 2
    assert kept.is_dir() and not ours.exists()


def test_the_child_sees_no_key() -> None:
    seen = child_environment({**os.environ, "GEMINI_API_KEY": "x", "GOOGLE_GEMINI_BASE_URL": "y"})
    assert not {"GEMINI_API_KEY", "GOOGLE_GEMINI_BASE_URL"} & set(seen)
    assert seen["AGY_CLI_DISABLE_AUTO_UPDATE"] == "1"
