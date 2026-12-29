"""The agy route: a plain call or none, a stop at the quota, and a limit on calls."""

from __future__ import annotations

import dataclasses
import json
import os
import signal
import stat
import subprocess
import sys
import threading
import time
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

#: With few calls at once, a quota error leaves calls that were never sent.
NEON = dataclasses.replace(helper_family("neon"), max_concurrency=4)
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
if user == "sleep": sys.stdout.flush(); time.sleep(30)
if user == "child":
    import subprocess
    child = subprocess.Popen(["sleep", "30"])
    log.open("a").write(json.dumps({{"child": child.pid}}) + "\n")
    sys.stdout.flush(); time.sleep(30)
if user == "tool": say(event="step_update", step_update={{"step_type": "tool", "tool_name": "read_file"}})
if user in ("quota", "broken"):
    status, code, words = (("RESOURCE_EXHAUSTED", 429, {quota!r}) if user == "quota" else ("UNAVAILABLE", 503, "try later"))
    say(event="result", result={{"status": "ERROR", "response": "", "error": words, "finished_reason": "error"}})
    print("AGY_ERROR: " + json.dumps({{"short_error": words, "status": status, "error_code": code}}), file=sys.stderr)
    sys.exit(3)
say(event="result", result={{"status": "SUCCESS", "response": "echo " + user + "\n", "usage": usage}})
'''
INIT = json.dumps({"event": "init", "init": {"agent": AGENT_NAME, "model": MODEL}})
SUCCESS = json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "yes"}})
CONVERSATION = "4b37dfef-0812-4c4e-8d7a-5173761eba54"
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
    answered = "\n".join([INIT, SUCCESS])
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


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.mark.parametrize("failure", [subprocess.TimeoutExpired("agy", 120), OSError("no agy")])
def test_a_failed_cleanup_keeps_the_answer_and_tries_its_ids_again(
        fake_agy, tmp_path, monkeypatch, failure) -> None:
    monkeypatch.setattr(agy_helper_backend, "CLEAN_EVERY", 2)
    cleaned, broken = [], [True]

    def clean(command, **_):
        cleaned.append(len(command) - 4)
        if broken[0]:
            raise failure

    caller = _caller(tmp_path)
    monkeypatch.setattr(agy_helper_backend.subprocess, "run", clean)
    replies = [caller.ask_all([_request(user)])[0] for user in "abc"]
    assert [reply.text for reply in replies] == ["echo a", "echo b", "echo c"]
    assert [row["call_id"] for row in _rows(tmp_path / "replies.jsonl")] == ["a", "b", "c"]
    assert cleaned == [2]
    broken[0] = False
    caller.ask_all([_request("d")])
    assert cleaned == [2, 4]


def test_calls_without_a_stored_reply_count_against_the_limit(fake_agy, tmp_path) -> None:
    family = dataclasses.replace(NEON, stage_call_limits={"judge": 2})
    for refusal in (AgyNotPlain, AgyNotPlain, CallLimitReached, CallLimitReached):
        with pytest.raises(refusal):
            _caller(tmp_path, family=family).ask_all([_request("swap")])
    assert len(fake_agy()) == 2


def test_a_call_is_counted_on_disk_before_it_is_sent(tmp_path) -> None:
    counts = tmp_path / "replies.sent_calls.jsonl"

    class Backend:
        family = NEON

        def send(self, request):
            assert [row["call_id"] for row in _rows(counts)] == ["a"]
            return HelperReply(request.call_id, "yes")

    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 0.01)
    ledger.open_stage("cell/judge", 0.01)
    assert open_capped_caller(Backend(), ledger, "cell/judge", tmp_path / "replies.jsonl").ask_all(
        [_request("a")])[0].text == "yes"


def test_a_stage_begun_before_the_count_goes_on_from_its_replies(fake_agy, tmp_path) -> None:
    family = dataclasses.replace(NEON, stage_call_limits={"judge": 3})
    _caller(tmp_path, family=family).ask_all([_request("a"), _request("b")])
    counts = tmp_path / "replies.sent_calls.jsonl"
    counts.unlink()
    stored = (tmp_path / "replies.jsonl").read_bytes()
    replies = _caller(tmp_path, family=family).ask_all([_request("a"), _request("b")])
    assert [reply.text for reply in replies] == ["echo a", "echo b"] and len(fake_agy()) == 2
    assert (tmp_path / "replies.jsonl").read_bytes() == stored and not counts.exists()
    _caller(tmp_path, family=family).ask_all([_request("c")])
    counts.open("a").write('{"calls_sent": 4, "ca')  # a crash cut this line off
    with pytest.raises(CallLimitReached):
        _caller(tmp_path, family=family).ask_all([_request("d")])
    assert [row["calls_sent"] for row in _rows(counts)] == [3] and len(fake_agy()) == 3


def test_a_family_without_call_limits_writes_no_count(tmp_path) -> None:
    class Backend:
        family = dataclasses.replace(NEON, stage_call_limits=None)

        def send(self, request):
            return HelperReply(request.call_id, "yes")

    ledger = open_spend_ledger(tmp_path / "ledger.jsonl", 0.01)
    ledger.open_stage("cell/judge", 0.01)
    open_capped_caller(Backend(), ledger, "cell/judge", tmp_path / "replies.jsonl").ask_all(
        [_request("a")])
    assert sorted(path.name for path in tmp_path.iterdir()) == ["ledger.jsonl", "replies.jsonl"]


@pytest.mark.parametrize("init", [None, "{}", '{"event": "init"}'])
def test_an_answer_that_names_no_model_is_refused(init) -> None:
    lines = [SUCCESS] if init is None else [init, SUCCESS]
    with pytest.raises(AgyNotPlain, match="without naming"):
        read_agy_events("c", MODEL, 0, "\n".join(lines), "")
    assert read_agy_events("c", MODEL, 0, "\n".join([INIT, SUCCESS]), "").text == "yes"


def test_the_agent_file_is_whole_or_absent_and_a_cut_one_is_replaced(tmp_path, monkeypatch) -> None:
    def killed(*_):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", killed)
        with pytest.raises(KeyboardInterrupt):
            open_agent_folder(tmp_path, "Be brief.")
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]
    folder = open_agent_folder(tmp_path, "Be brief.")
    path = folder / ".agents" / "agents" / f"{AGENT_NAME}.md"
    path.write_text("---\nna")
    check_plain_call(agy_arguments(MODEL, 300), open_agent_folder(tmp_path, "Be brief."),
                     "Be brief.")
    assert path.read_text() == agent_file_text("Be brief.")


def test_a_symbolic_link_in_or_as_the_folder_is_refused(tmp_path) -> None:
    folder, other = open_agent_folder(tmp_path / "root", "x"), tmp_path / "other"
    other.mkdir()
    (folder / "link").symlink_to(other)
    with pytest.raises(AgyNotPlain, match="symbolic link"):
        check_plain_call(agy_arguments(MODEL, 300), folder, "x")
    (folder / "link").unlink()
    folder.rename(tmp_path / "moved")
    folder.symlink_to(tmp_path / "moved")
    with pytest.raises(AgyNotPlain, match="symbolic link"):
        check_plain_call(agy_arguments(MODEL, 300), folder, "x")
    with pytest.raises(AgyNotPlain, match="symbolic link"):
        open_agent_folder(tmp_path / "root", "x")


def _wait_until(holds, seconds: float = 10) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if holds():
            return True
        time.sleep(0.02)
    return False


def _has_ended(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_a_timeout_ends_what_agy_started_and_deletes_its_conversation(fake_agy) -> None:
    slow = agy_helper_backend.AgyHelperBackend(NEON, timeout_seconds=-18.0)
    assert "no answer in 2 s" in slow.send(_request("child")).error
    [child] = [row["child"] for row in fake_agy() if "child" in row]
    assert _wait_until(lambda: _has_ended(child))
    slow.close()
    assert [row["clean"][3:] for row in fake_agy() if "clean" in row] == [[CONVERSATION]]


_LAUNCHER = """
import os, signal, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from src.family_grid import agy_helper_backend as route
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.helper_family_registry import helper_family
tempfile.tempdir = os.environ["HOME"] = sys.argv[1]
if sys.argv[2] == "own":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(7))
own = signal.getsignal(signal.SIGTERM)
route.clean_up_on_sigterm()
if sys.argv[2] == "own":
    assert signal.getsignal(signal.SIGTERM) is own
    signal.raise_signal(signal.SIGTERM)
with ThreadPoolExecutor(1) as pool:
    backend = route.AgyHelperBackend(helper_family("neon"))
    pool.submit(backend.send, HelperRequest("c", HelperRole.JUDGE, "s", "child", 30)).result()
"""


def _launcher(tmp_path: Path, handler: str) -> subprocess.Popen:
    source = str(Path(agy_helper_backend.__file__).resolve().parents[2])
    return subprocess.Popen([sys.executable, "-c", _LAUNCHER, str(tmp_path / "t"), handler],
                            env={**os.environ, "PYTHONPATH": source})


def test_sigterm_ends_the_running_call_and_deletes_its_conversation(fake_agy, tmp_path) -> None:
    launcher = _launcher(tmp_path, "none")
    try:
        # The launcher's imports alone can take more than 10 seconds on a busy machine.
        assert _wait_until(lambda: any("child" in row for row in fake_agy()), 90)
        launcher.terminate()
        assert launcher.wait(timeout=20) == -signal.SIGTERM
    finally:
        launcher.kill()
    [child] = [row["child"] for row in fake_agy() if "child" in row]
    assert _wait_until(lambda: _has_ended(child))
    assert [row["clean"][3:] for row in fake_agy() if "clean" in row] == [[CONVERSATION]]


def test_a_sigterm_handler_of_the_launcher_stays(fake_agy, tmp_path) -> None:
    assert _launcher(tmp_path, "own").wait(timeout=90) == 7


def test_no_waiting_call_goes_out_after_the_quota_error(tmp_path, monkeypatch) -> None:
    """The next call waits for the slot, and takes it before the reply is stored."""
    capped_helper_caller.forget_quota_stops()
    sent, passed = [], threading.Event()
    family = dataclasses.replace(NEON, key="one slot", max_concurrency=1)

    class Backend:
        def __init__(self):
            self.family = family

        def send(self, request):
            sent.append(request.call_id)
            passed.wait(0.2)
            return HelperReply(request.call_id, None, status=429, error="quota")

    def caller(name):
        ledger = open_spend_ledger(tmp_path / f"{name}.ledger", 0.01)
        ledger.open_stage(f"{name}/judge", 0.01)
        return open_capped_caller(Backend(), ledger, f"{name}/judge", tmp_path / f"{name}.jsonl")

    append = capped_helper_caller.HelperReplyFile.append

    def slow_append(*args):  # gives the waiting call time to take the free slot
        time.sleep(0.3)
        append(*args)

    monkeypatch.setattr(capped_helper_caller.HelperReplyFile, "append", slow_append)
    callers, refused = [caller(name) for name in "abc"], []

    def ask(one):
        with pytest.raises(HelperQuotaReached):
            one.ask_all([_request("q")])
        refused.append(one)

    threads = [threading.Thread(target=ask, args=(one,)) for one in callers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    capped_helper_caller.forget_quota_stops()
    assert len(sent) == 1 and len(refused) == 3
