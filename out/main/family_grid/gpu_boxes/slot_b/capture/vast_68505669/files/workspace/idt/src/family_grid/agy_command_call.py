"""One plain completion through the ``agy`` tool: its arguments, its agent and its answer.

``agy`` is an agent tool. A helper call must be a plain completion, so each call runs an agent
of our own with no tool, denies every action a tool could ask for, and is refused when a
required flag is missing. An answer that shows a tool step counts as a failure.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from src.family_grid.helper_call_records import HelperReply

__all__ = ["AGENT_NAME", "AgyNotPlain", "QUOTA_STATUS", "agent_file_text", "agy_arguments",
           "check_plain_call", "child_environment", "open_agent_folder", "read_agy_events",
           "user_message_line"]

AGENT_NAME = "plain-completion"
#: The status a reply carries when agy says that the account's quota is used up.
QUOTA_STATUS = 429
_AGENT_PATH = Path(".agents") / "agents" / f"{AGENT_NAME}.md"
_AGENT_HEAD = f"""---
name: {AGENT_NAME}
description: Answers one message with text.
tools: []
excludeDefaultComponents: true
mainAgent: true
subagent: false
commandExecutionPolicy: off
---
"""
#: No credit is spent past the quota, no API key is billed, and no action is allowed.
_SESSION_SETTINGS = {
    "useG1Credits": False, "modelProvider": "", "agentMode": "", "enableTerminalSandbox": True,
    "allowNonWorkspaceAccess": False,
    "permissions": {"allow": [], "ask": [], "deny": [
        "command(*)", "unsandboxed(*)", "read_file(*)", "write_file(*)", "read_url(*)",
        "execute_url(*)", "download_url(*)", "mcp(*)"]}}
_REQUIRED_SWITCHES = ("--disable-slash-commands", "--no-server", "--sandbox")
_REQUIRED_VALUES = {"--agent": AGENT_NAME, "--input-format": "stream-json",
                    "--output-format": "stream-json",
                    "--settings": json.dumps(_SESSION_SETTINGS, sort_keys=True)}
#: Each of these gives the call tools, another conversation's text or another machine.
_FORBIDDEN = ("--dangerously-skip-permissions", "--add-dir", "--continue", "-c", "--conversation",
              "--resume", "-r", "--remote-agent", "--remote-control", "--server", "--mode",
              "--project", "--hub")
_PASSED_ON = ("HOME", "PATH", "USER", "LOGNAME", "TMPDIR", "LANG")
_PLAIN_STEPS = frozenset({"user_input", "agent_response", "checkpoint", "error_message"})
_QUOTA_WORDS = re.compile(r"RESOURCE_EXHAUSTED|quota (?:limit )?reached|code 429", re.IGNORECASE)


class AgyNotPlain(RuntimeError):
    """This call would not be, or was not, a plain completion by the asked model."""


def agent_file_text(system: str) -> str:
    """The agent whose whole system prompt is ``system``.

    agy turns a first-level Markdown heading into a tag, so such a text would be changed.
    """
    if re.search(r"^(# |---\s*$)", system, re.MULTILINE):
        raise AgyNotPlain("the system text holds a Markdown heading or rule that agy rewrites")
    return _AGENT_HEAD + (f"\n{system}\n" if system else "")


def open_agent_folder(root: Path, system: str) -> Path:
    """A folder outside every repository that holds only the agent for ``system``."""
    if any((parent / ".git").exists() for parent in (root.resolve(), *root.resolve().parents)):
        raise AgyNotPlain("agy would run inside a repository and could read its files")
    text = agent_file_text(system)
    folder = root / hashlib.sha256(text.encode()).hexdigest()[:16]
    _refuse_links(folder)
    path = folder / _AGENT_PATH
    if not path.is_file() or path.read_bytes() != text.encode():
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_whole(root, path, text)
    return folder


def _write_whole(root: Path, path: Path, text: str) -> None:
    """Put the file in place in one step, so that a kill never leaves a part of it."""
    handle, name = tempfile.mkstemp(dir=root, prefix="agent_", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(text.encode())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _refuse_links(folder: Path) -> None:
    """A link would let agy, or us, reach files outside the folder."""
    links = [str(path) for path in (folder, *folder.rglob("*")) if path.is_symlink()]
    if links:
        raise AgyNotPlain(f"symbolic links in the folder of a call: {links}")


def agy_arguments(model: str, timeout_seconds: float) -> list[str]:
    """Everything after the executable's name."""
    flags = [*_REQUIRED_SWITCHES, "--model", model, "--print-timeout", f"{timeout_seconds:g}s",
             "--log-file", os.devnull]
    for name, value in _REQUIRED_VALUES.items():
        flags += [name, value]
    return flags


def check_plain_call(arguments: Sequence[str], folder: Path, system: str) -> None:
    """Raise ``AgyNotPlain`` unless every flag and the agent file keep the call plain."""
    given = {name: arguments[n + 1] for n, name in enumerate(arguments[:-1])
             if name in _REQUIRED_VALUES}
    wrong = [name for name in _REQUIRED_SWITCHES if name not in arguments]
    wrong += [name for name, value in _REQUIRED_VALUES.items() if given.get(name) != value]
    wrong += [name for name in arguments if name.split("=")[0] in _FORBIDDEN]
    if wrong:
        raise AgyNotPlain(f"flags that are missing, changed or forbidden: {wrong}")
    _refuse_links(folder)
    path = folder / _AGENT_PATH
    others = sorted(p.name for p in folder.rglob("*") if not p.is_dir() and p != path)
    if others or not path.is_file() or path.read_text(encoding="utf-8") != agent_file_text(system):
        raise AgyNotPlain(f"{folder} does not hold exactly the agent of this call: {others}")


def child_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """What agy may see. No provider key is passed on, and agy may not update itself midway."""
    kept = {name: environment[name] for name in _PASSED_ON if name in environment}
    return {**kept, "AGY_CLI_DISABLE_AUTO_UPDATE": "1"}


def user_message_line(user: str) -> str:
    """The one line agy reads. The text never stands on the command line."""
    return json.dumps({"event": "user", "message": {"content": user}}) + "\n"


def _events(stdout: str) -> list[dict[str, Any]]:
    events = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _error_line(stderr: str) -> dict[str, Any]:
    """agy's own error object, from the line ``AGY_ERROR: {...}``."""
    found = re.search(r"^AGY_ERROR: (\{.*\})\s*$", stderr, re.MULTILINE)
    try:
        return json.loads(found.group(1)) if found else {}
    except json.JSONDecodeError:
        return {}


def read_agy_events(call_id: str, model: str, exit_code: int, stdout: str,
                    stderr: str) -> HelperReply:
    """One finished process as a reply. Raise when it was not the plain call we asked for."""
    events = _events(stdout)
    result = next((e["result"] for e in reversed(events) if e.get("event") == "result"), {})
    error = _error_line(stderr)
    words = str(error.get("short_error") or result.get("error") or "")
    # agy may also say it on stderr alone, without its error object.
    said_plainly = _QUOTA_WORDS.search(stderr) if exit_code else None
    if (error.get("status") == "RESOURCE_EXHAUSTED" or _QUOTA_WORDS.search(words)
            or said_plainly):
        return HelperReply(call_id, None, status=QUOTA_STATUS,
                           error=words or stderr.strip()[-300:])
    init = next((e.get("init") or {} for e in events if e.get("event") == "init"), {})
    if init and (init.get("agent"), init.get("model")) != (AGENT_NAME, model):
        raise AgyNotPlain(f"agy ran agent {init.get('agent')!r} on {init.get('model')!r}")
    usage = result.get("usage") or {}
    facts = {"tokens_in": usage.get("input_tokens"), "tokens_out": usage.get("output_tokens"),
             "thinking_tokens": usage.get("thinking_tokens"),
             "cached_tokens": usage.get("cache_read_tokens"),
             "model_snapshot": init.get("model"), "provider": "agy"}
    steps = [e["step_update"] for e in events if e.get("event") == "step_update"]
    other = sorted({str(s.get("step_type")) for s in steps} - _PLAIN_STEPS)
    if other or result.get("denied_actions"):
        return HelperReply(call_id, None, error=f"agy took steps that are no plain answer: {other}",
                           **facts)
    # agy ends every answer with one line break of its own.
    text = str(result.get("response") or "").removesuffix("\n")
    ended = result.get("status")
    if exit_code or ended != "SUCCESS" or result.get("finished_reason") or not text.strip():
        code = error.get("error_code")
        said = words or f"agy exited {exit_code} with status {ended}, no text"
        return HelperReply(call_id, None, status=code if isinstance(code, int) else None,
                           error=said, **facts)
    if not init:
        raise AgyNotPlain("agy gave an answer without naming the agent and the model that ran")
    return HelperReply(call_id, text, finish_reason=ended, status=200, **facts)
