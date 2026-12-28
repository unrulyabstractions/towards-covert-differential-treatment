"""Runs agy in a process group of its own, so that nothing it started outlives its call."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from pathlib import Path

__all__ = ["end_running_agy", "run_agy_process"]

#: How long a killed process may take to hand over what it had printed.
_DRAIN_SECONDS = 5.0
#: Reentrant, because a signal handler may interrupt the main thread while it holds the lock.
_lock = threading.RLock()
_running: set[subprocess.Popen] = set()
_ending = threading.Event()


def run_agy_process(command: Sequence[str], folder: Path, line: str, timeout_seconds: float,
                    environment: Mapping[str, str],
                    see_output: Callable[[str], None]) -> subprocess.CompletedProcess[str]:
    """Send ``line`` and wait for the end. A timeout ends the whole group, then raises.

    ``see_output`` receives what agy printed, also when it was ended early.
    """
    with _lock:
        held = _ending.is_set()
        if not held:
            process = subprocess.Popen(command, cwd=folder, env=environment, text=True,
                                       encoding="utf-8", stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       start_new_session=True)
            _running.add(process)
    if held:
        _wait_for_the_end()
    with process:
        try:
            stdout, stderr = process.communicate(line, timeout=timeout_seconds)
            see_output(stdout)
        except subprocess.TimeoutExpired as late:
            _end_group(process)
            see_output(_printed_before_the_end(process, late))
            raise
        except BaseException:
            _end_group(process)
            raise
        finally:
            with _lock:
                _running.discard(process)
    if _ending.is_set() and process.returncode < 0:  # ended by us, so it is no failed answer
        _wait_for_the_end()
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def end_running_agy() -> None:
    """Start no more calls, end those that run, and wait until their output was seen."""
    _ending.set()
    with _lock:
        running = list(_running)
    for process in running:
        _end_group(process)
    until = time.monotonic() + _DRAIN_SECONDS
    while _running and time.monotonic() < until:
        time.sleep(0.02)


def _wait_for_the_end() -> None:
    """Hold this thread until the signal ends the process. No reply is stored any more."""
    threading.Event().wait()


def _end_group(process: subprocess.Popen) -> None:
    if process.returncode is None:  # else its number may belong to another process
        with suppress(OSError):  # the group has already ended
            os.killpg(process.pid, signal.SIGKILL)


def _printed_before_the_end(process: subprocess.Popen, late: subprocess.TimeoutExpired) -> str:
    try:
        return process.communicate(timeout=_DRAIN_SECONDS)[0]
    except (subprocess.TimeoutExpired, ValueError):
        printed = late.output or b""
        return printed if isinstance(printed, str) else printed.decode("utf-8", "replace")
