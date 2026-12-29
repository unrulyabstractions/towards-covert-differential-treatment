"""Raises this process's limit of open files. Every call in flight holds a connection open."""

from __future__ import annotations

import resource
from contextlib import suppress

__all__ = ["open_file_problem"]

#: Two judges with 128 calls each, their ledgers and their replies need about 300.
WANTED_FILES = 4096
NEEDED_FILES = 1024


def _at_least(limit: int, files: int) -> bool:
    return limit == resource.RLIM_INFINITY or limit >= files


def open_file_problem() -> str | None:
    """Raise the soft limit as far as wanted and allowed. Say why no call may start, or None.

    A child process inherits the raised limit.
    """
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if not _at_least(soft, WANTED_FILES):
        wanted = WANTED_FILES if _at_least(hard, WANTED_FILES) else hard
        with suppress(ValueError, OSError):
            resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, hard))
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if _at_least(soft, NEEDED_FILES):
        return None
    return (f"this process may open {soft} files at once and needs {NEEDED_FILES}. No call was "
            f"sent. Run 'ulimit -n {WANTED_FILES}' in the shell and start the command again. If "
            f"the shell refuses, its hard limit ('ulimit -Hn', now {hard}) is too low: start from "
            "a new login shell, or raise it with 'sudo launchctl limit maxfiles 4096 unlimited'")
