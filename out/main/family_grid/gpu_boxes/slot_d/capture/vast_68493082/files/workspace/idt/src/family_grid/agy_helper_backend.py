"""Calls to a helper family through the owner's ``agy`` tool, one process per call.

agy bills no dollars per call. It draws on the account's quota, which other work shares, so
the callers stop at the first quota error (``capped_helper_caller``).
"""

from __future__ import annotations

import atexit
import os
import re
import shutil
import signal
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
from src.family_grid.agy_process_group import end_running_agy, run_agy_process
from src.family_grid.helper_call_records import HelperFamily, HelperReply, HelperRequest

__all__ = ["AGY_VARIABLE", "TERMS_VARIABLE", "AgyHelperBackend", "agy_problem",
           "clean_up_on_sigterm", "find_agy"]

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
_CLEAN_SECONDS = 120.0
#: Whoever sends SIGTERM may soon send SIGKILL.
_CLEAN_SECONDS_AT_SIGTERM = 20.0
_CONVERSATION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_TRANSCRIPTS = Path(".gemini") / "antigravity-cli" / "brain"
KeepPayload = Callable[[HelperRequest, int | None, Mapping[str, Any]], None]
_backends: list[AgyHelperBackend] = []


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
        # Reentrant, because the SIGTERM handler may interrupt a thread that holds it.
        self._lock, self._finished, self._clean_at = threading.RLock(), [], CLEAN_EVERY
        _backends.append(self)
        atexit.register(self.close)

    def send(self, request: HelperRequest) -> HelperReply:
        with self._lock:
            folder = open_agent_folder(self._root, request.system)
        arguments = agy_arguments(self.family.model_id, self._timeout)
        check_plain_call(arguments, folder, request.system)
        try:
            return self._run(request, arguments, folder)
        finally:
            self._clean_in_groups()

    def _run(self, request: HelperRequest, arguments: Sequence[str], folder: Path) -> HelperReply:
        started, limit = time.monotonic(), self._timeout + _GRACE_SECONDS
        try:
            done = run_agy_process([self._executable, *arguments], folder,
                                   user_message_line(request.user), limit,
                                   child_environment(os.environ), self._remember)
        except subprocess.TimeoutExpired:
            return HelperReply(request.call_id, None, provider="agy",
                               error=f"agy gave no answer in {limit:g} s")
        if self._keep_payload is not None:
            self._keep_payload(request, done.returncode, {
                "seconds": time.monotonic() - started, "stdout": done.stdout,
                "stderr": done.stderr})
        return read_agy_events(request.call_id, self.family.model_id, done.returncode,
                               done.stdout, done.stderr)

    def _remember(self, stdout: str) -> None:
        """Note the stored conversation of a call that has ended."""
        named = re.findall(r'"conversation_id":"([^"]+)"', stdout)[:1]
        with self._lock:
            self._finished += [i for i in named if _CONVERSATION_ID.fullmatch(i)]

    def _clean_in_groups(self) -> None:
        with self._lock:
            if len(self._finished) < self._clean_at:
                return
            ready = self.take_finished()
        deleted = self._delete(ready, _CLEAN_SECONDS)
        with self._lock:
            if not deleted:
                self._finished += ready
            self._clean_at = len(self._finished) + CLEAN_EVERY

    def take_finished(self) -> list[str]:
        """The stored conversations that wait for their deletion. The caller deletes them."""
        with self._lock:
            ready, self._finished = self._finished, []
        return ready

    def close(self) -> None:
        """Delete the stored conversations of the calls that are left."""
        ready = self.take_finished()
        if not self._delete(ready, _CLEAN_SECONDS):
            with self._lock:
                self._finished += ready

    def _delete(self, conversation_ids: Sequence[str], timeout_seconds: float) -> bool:
        """Whether agy's command ran to its end. A failure here never fails a call."""
        if not conversation_ids:  # agy might read a call without ids as "all"
            return True
        try:
            subprocess.run([self._executable, "conversations", "clean", "--yes",
                            *conversation_ids], capture_output=True, timeout=timeout_seconds,
                           stdin=subprocess.DEVNULL, check=False, cwd=self._root,
                           env=child_environment(os.environ))
        except (subprocess.SubprocessError, OSError):
            return False
        # agy's own command leaves each conversation's folder of transcripts behind.
        for conversation_id in conversation_ids:
            shutil.rmtree(Path.home() / _TRANSCRIPTS / conversation_id, ignore_errors=True)
        return True


def clean_up_on_sigterm() -> None:
    """End the running calls and delete their conversations before SIGTERM ends this process.

    Call it from the main thread. A handler that the program has set stays as it is.
    """
    if signal.getsignal(signal.SIGTERM) is signal.SIG_DFL:
        signal.signal(signal.SIGTERM, _clean_up_and_end)


def _clean_up_and_end(signum: int, frame: object) -> None:
    signal.signal(signum, signal.SIG_DFL)  # a second signal ends the process at once
    try:
        end_running_agy()
        if finished := [i for backend in _backends for i in backend.take_finished()]:
            _backends[0]._delete(finished, _CLEAN_SECONDS_AT_SIGTERM)
    finally:
        os.kill(os.getpid(), signum)
