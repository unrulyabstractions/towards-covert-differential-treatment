"""Calls to a Claude model through the owner's Claude Code sign-in, one ``claude -p`` process per call.

A call bills no dollars. It draws on the subscription's usage windows, which the owner's other
sessions share, so no call is sent once a window is used up to ``STOP_SHARE``.

The request holds the caller's system text and user text, no tool, no settings file and no memory.
It switches thinking off, or, for a model that always thinks, asks for the family's low effort. Claude Code adds two fixed texts that no setting removes: the line "You are a Claude
agent, built on Anthropic's Claude Agent SDK." before the system text, and a note with the
account's email address before the user text. Read from the request body of version 2.1.358.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

from src.family_grid.helper_call_records import (HelperFamily, HelperQuotaReached, HelperReply,
                                                 HelperRequest)

__all__ = ["HIGHEST_STOP_SHARE", "STOP_SHARE", "ClaudeCodeBackend", "claude_arguments", "claude_code_problem",
           "claude_environment", "read_claude_events"]

#: The share of a usage window at which the calls stop. The rest is for the owner's sessions.
STOP_SHARE = 0.70
#: The highest share that one launch may set. Only the owner sets a share above ``STOP_SHARE``.
HIGHEST_STOP_SHARE = 0.98
#: A variable that sets another share for one launch. One above ``HIGHEST_STOP_SHARE`` is refused.
_LOWER_STOP_SHARE = "FAMILY_GRID_USAGE_STOP_SHARE"
TIMEOUT_SECONDS = 180.0
#: All that a call inherits. An ANTHROPIC_API_KEY would bill its account instead of the subscription.
_KEPT_VARIABLES = ("HOME", "USER", "PATH", "TMPDIR")
_SETTINGS = {
    "LANG": "en_US.UTF-8",
    "CLAUDE_CODE_EFFORT_LEVEL": "unset", "DISABLE_PROMPT_CACHING": "1",
    # No text of its own about the machine, the date or the program, and no file for an @ in a reply.
    "CLAUDE_CODE_DISABLE_ENVIRONMENT_INFO": "1", "CLAUDE_CODE_DISABLE_CURRENT_DATE": "1",
    "CLAUDE_CODE_ATTRIBUTION_HEADER": "0", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    # The caller retries, so that it can count every attempt.
    "CLAUDE_CODE_MAX_RETRIES": "0"}
#: What Claude Code says, without a status, when the model reached the cap before it had finished.
_CAP_WORDS = "output token maximum"
#: The limit type of an answer that refuses one call because too many run at once. It says nothing about
#: a usage window: the caller asks again, with fewer calls in flight.
_AT_ONCE = "concurrents"
KeepPayload = Callable[[HelperRequest, int | None, Mapping[str, Any]], None]


def _stop_share() -> float:
    share = float(os.environ.get(_LOWER_STOP_SHARE, STOP_SHARE))
    if not 0 < share <= HIGHEST_STOP_SHARE:
        raise ValueError(f"{_LOWER_STOP_SHARE} is {share:g}, and it must lie above 0 and be at most "
                         f"{HIGHEST_STOP_SHARE:g}")
    return share


def claude_arguments(model_id: str, system: str) -> list[str]:
    """The flags of one plain call: one turn of one model under this system text."""
    return ["-p", "--model", model_id, "--system-prompt", system, "--tools", "", "--safe-mode",
            "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
            "--no-session-persistence", "--max-turns", "1", "--output-format", "stream-json",
            "--verbose"]


def claude_environment(inherited: Mapping[str, str], max_tokens: int,
                       thinking: Mapping[str, Any]) -> dict[str, str]:
    """All variables of one call. ``thinking`` is the family's ``thinking_off``.

    It goes into the request body as it is: MAX_THINKING_TOKENS does not switch Claude Haiku 5.5's
    thinking off, and Claude Sonnet 5.6 answers a request with thinking disabled by an error.
    """
    disabled = thinking.get("thinking") == {"type": "disabled"}
    return {name: inherited[name] for name in _KEPT_VARIABLES if name in inherited} | _SETTINGS | {
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(max_tokens),
        "CLAUDE_CODE_EXTRA_BODY": json.dumps(dict(thinking))} | (
            {"CLAUDE_CODE_DISABLE_THINKING": "1"} if disabled else {})


@cache
def _signed_in_by(executable: str) -> str:
    done = subprocess.run([executable, "auth", "status"], capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL, env=claude_environment(os.environ, 1, {}), check=False)
    try:
        return str(json.loads(done.stdout).get("authMethod"))
    except ValueError:
        return "nothing"


def claude_code_problem() -> str | None:
    """Why no call can go through the subscription, or None. It asks no model."""
    executable = shutil.which("claude")
    if executable is None:
        return "the claude command is not installed"
    if (method := _signed_in_by(executable)) != "claude.ai":
        return f"claude is signed in by {method}, and these calls need a Claude subscription"
    return None


def _failed(call_id: str, error: str, status: int | None = None) -> HelperReply:
    return HelperReply(call_id, None, provider="claude_code", status=status, error=error[:300],
                       billed_usd=0.0)


def read_claude_events(call_id: str, model_id: str, code: int, stdout: str,
                       stderr: str) -> tuple[HelperReply, Mapping[str, Any]]:
    """The answer of one process, and what it said about the usage windows."""
    events = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
    last = {event.get("type"): event for event in events}
    limits = last.get("rate_limit_event", {}).get("rate_limit_info", {})
    result = last.get("result")
    if result is None:
        return _failed(call_id, f"claude ended with code {code} and no answer: {stderr[-200:]}"), limits
    if result.get("is_error"):
        words, status = str(result.get("result")), result.get("api_error_status")
        if _CAP_WORDS in words:  # an answer that the cap cut short, not a lost call
            status = 200
        return _failed(call_id, words, status if isinstance(status, int) else None), limits
    if (models := sorted(result.get("modelUsage") or {})) != [model_id]:
        return _failed(call_id, f"{models} answered, and {model_id} was asked", 403), limits
    usage, text = result["usage"], result.get("result") or ""
    reason = result.get("stop_reason")
    error = ("the model refused: its safeguards flagged the text" if reason == "refusal"
             else None if text.strip()
             else f"no visible text (finish_reason={reason!r})")
    version = next((e["claude_code_version"] for e in events if "claude_code_version" in e), "")
    written, cached = usage.get("cache_creation_input_tokens", 0), usage.get("cache_read_input_tokens", 0)
    return HelperReply(
        call_id, None if error else text, tokens_in=usage["input_tokens"] + written + cached,
        tokens_out=usage["output_tokens"],
        thinking_tokens=(usage.get("output_tokens_details") or {}).get("thinking_tokens"),
        finish_reason=reason, model_snapshot=model_id, provider=f"claude_code {version}".strip(),
        status=200, error=error, cached_tokens=cached, billed_usd=0.0,
        cache_write_tokens=written), limits


class _UsageWindows:
    """What the last answers said about the subscription's windows. All calls of a process share it."""

    def __init__(self) -> None:
        self._lock, self._shares, self._stop, self._calls = threading.Lock(), {}, None, 0

    def check(self) -> None:
        if self._stop:
            raise HelperQuotaReached(self._stop)

    def note(self, limits: Mapping[str, Any]) -> None:
        with self._lock:
            self._calls += 1
            for name, window in (limits.get("unifiedWindows") or {}).items():
                share = float(window.get("utilization") or 0.0)
                if share > self._shares.get(name, -1.0):
                    self._shares[name] = share
                    print(f"USAGE WINDOW {name}: {share:.0%} used after {self._calls:,} calls of this "
                          "process", file=sys.stderr, flush=True)
                if share >= (stop := _stop_share()):
                    self._stop = (f"the subscription's {name} window is {share:.0%} used, and these calls "
                                  f"stop at {stop:.0%}. It resets at {window.get('resetsAt')}. "
                                  "Every answer is stored")
            used_up = limits.get("status") == "rejected" and limits.get("rateLimitType") != _AT_ONCE
            if used_up or limits.get("isUsingOverage"):
                self._stop = f"the subscription takes no more calls: {limits.get('rateLimitType')} window"


_windows = _UsageWindows()


class ClaudeCodeBackend:
    """One ``claude -p`` process per ``send``, in an empty folder. Threads may share it."""

    def __init__(self, family: HelperFamily, keep_payload: KeepPayload | None = None) -> None:
        if problem := claude_code_problem():
            raise RuntimeError(problem)
        _stop_share()  # a wrong share is refused before the first call
        self.family, self._keep_payload = family, keep_payload
        # The link moves when Claude Code updates itself, and a new version may add other texts.
        self._executable = os.path.realpath(str(shutil.which("claude")))
        self._folder = Path(tempfile.mkdtemp(prefix="plain_completions_"))

    def send(self, request: HelperRequest) -> HelperReply:
        _windows.check()
        # A file, since claude gives up on a pipe that a busy machine has not filled within 3 seconds.
        with tempfile.TemporaryFile() as user_text:
            user_text.write(request.user.encode())
            user_text.seek(0)
            try:
                done = subprocess.run(
                    [self._executable, *claude_arguments(self.family.model_id, request.system)],
                    stdin=user_text, capture_output=True, text=True, encoding="utf-8", check=False,
                    timeout=TIMEOUT_SECONDS, cwd=self._folder,
                    env=claude_environment(os.environ, request.max_tokens + self.family.thinking_room,
                                           self.family.thinking_off))
            except subprocess.TimeoutExpired:
                return _failed(request.call_id, f"claude gave no answer in {TIMEOUT_SECONDS:g} s")
        reply, limits = read_claude_events(request.call_id, self.family.model_id, done.returncode,
                                           done.stdout, done.stderr)
        _windows.note(limits)
        if self._keep_payload is not None:
            self._keep_payload(request, reply.status, {"text": reply.text, "error": reply.error,
                                                       "limits": dict(limits)})
        return reply
