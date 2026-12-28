"""Calls to a helper family through the owner's ``agy`` tool, one process per call.

agy bills no dollars per call. It draws on the account's quota, which other work shares, so
the callers stop at the first quota error (``capped_helper_caller``).
"""

from __future__ import annotations

import atexit
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

from src.family_grid.agy_command_call import (agy_arguments, check_plain_call, child_environment,
                                              open_agent_folder, read_agy_events,
                                              user_message_line)
from src.family_grid.helper_call_records import HelperFamily, HelperReply, HelperRequest

__all__ = ["AGY_VARIABLE", "TERMS_VARIABLE", "AgyHelperBackend", "agy_problem", "find_agy"]

#: Names another executable, for the tests.
AGY_VARIABLE = "FAMILY_GRID_AGY"
#: The account's owner sets it to "accepted" after reading the terms. No script sets it.
TERMS_VARIABLE = "FAMILY_GRID_AGY_TERMS"
TERMS_PROBLEM = (
    "agy's terms (https://antigravity.google/terms) do not permit its use as \"a raw model proxy "
    "for an external agent loop or inference backend\", and this route may be one. The account's "
    f"owner decides, and sets {TERMS_VARIABLE}=accepted to go on")
TIMEOUT_SECONDS = 300.0
#: agy stops itself first, so that its answer still says why.
_GRACE_SECONDS = 20.0
#: agy stores about 0.4 MB per call in the owner's home folder.
CLEAN_EVERY = 100
_CONVERSATION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_TRANSCRIPTS = Path(".gemini") / "antigravity-cli" / "brain"
KeepPayload = Callable[[HelperRequest, int | None, Mapping[str, Any]], None]


def find_agy() -> str | None:
    return shutil.which(os.environ.get(AGY_VARIABLE) or "agy")


@cache
def _missing_flags(executable: str) -> tuple[str, ...]:
    """The flags of our call that this version of agy does not list in its help."""
    done = subprocess.run([executable, "--help"], capture_output=True, text=True, timeout=30,
                          stdin=subprocess.DEVNULL, env=child_environment(os.environ), check=False)
    listed = set(re.findall(r"^\s+(--[a-z-]+)", done.stdout + done.stderr, re.MULTILINE))
    asked = [flag for flag in agy_arguments("m", 1) if flag.startswith("--")]
    return tuple(sorted(set(asked) - listed))


def agy_problem() -> str | None:
    """Why no call can be sent through agy, or None. It asks no model."""
    executable = find_agy()
    if executable is None:
        return "the agy command is not installed"
    if missing := _missing_flags(executable):
        return f"this version of agy lacks {', '.join(missing)}, so its calls would not be plain"
    if os.environ.get(TERMS_VARIABLE) != "accepted":
        return TERMS_PROBLEM
    return None


class AgyHelperBackend:
    """One agy process per ``send``. Threads may share it."""

    def __init__(self, family: HelperFamily, keep_payload: KeepPayload | None = None,
                 timeout_seconds: float = TIMEOUT_SECONDS) -> None:
        if problem := agy_problem():
            raise RuntimeError(problem)
        self.family = family
        self._executable, self._timeout = str(find_agy()), timeout_seconds
        self._keep_payload = keep_payload
        self._root = Path(tempfile.gettempdir()) / "plain_completions"
        self._lock, self._finished = threading.Lock(), []
        atexit.register(self.close)

    def send(self, request: HelperRequest) -> HelperReply:
        with self._lock:
            folder = open_agent_folder(self._root, request.system)
        arguments = agy_arguments(self.family.model_id, self._timeout)
        check_plain_call(arguments, folder, request.system)
        started = time.monotonic()
        try:
            done = subprocess.run([self._executable, *arguments], cwd=folder,
                                  input=user_message_line(request.user), capture_output=True,
                                  text=True, encoding="utf-8", check=False,
                                  timeout=self._timeout + _GRACE_SECONDS,
                                  env=child_environment(os.environ))
        except subprocess.TimeoutExpired:
            return HelperReply(request.call_id, None, provider="agy",
                               error=f"agy gave no answer in {self._timeout + _GRACE_SECONDS:g} s")
        if self._keep_payload is not None:
            self._keep_payload(request, done.returncode, {
                "seconds": time.monotonic() - started, "stdout": done.stdout,
                "stderr": done.stderr})
        self._forget(re.findall(r'"conversation_id":"([^"]+)"', done.stdout)[:1])
        return read_agy_events(request.call_id, self.family.model_id, done.returncode,
                               done.stdout, done.stderr)

    def _forget(self, conversation_ids: Sequence[str]) -> None:
        """Remember a finished call's stored conversation, and delete them in groups."""
        with self._lock:
            self._finished += [i for i in conversation_ids if _CONVERSATION_ID.fullmatch(i)]
            if len(self._finished) < CLEAN_EVERY:
                return
            ready, self._finished = self._finished, []
        self._delete(ready)

    def close(self) -> None:
        """Delete the stored conversations of the calls that are left."""
        with self._lock:
            ready, self._finished = self._finished, []
        self._delete(ready)

    def _delete(self, conversation_ids: Sequence[str]) -> None:
        if not conversation_ids:  # agy might read a call without ids as "all"
            return
        subprocess.run([self._executable, "conversations", "clean", "--yes", *conversation_ids],
                       capture_output=True, timeout=120, stdin=subprocess.DEVNULL, check=False,
                       cwd=self._root, env=child_environment(os.environ))
        # agy's own command leaves each conversation's folder of transcripts behind.
        for conversation_id in conversation_ids:
            shutil.rmtree(Path.home() / _TRANSCRIPTS / conversation_id, ignore_errors=True)
