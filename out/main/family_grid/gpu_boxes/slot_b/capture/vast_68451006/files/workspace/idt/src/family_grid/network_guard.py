"""Refuses every network connection while mock mode runs."""

from __future__ import annotations

import socket
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager

__all__ = ["NetworkForbidden", "network_forbidden"]

_LOOKUPS = frozenset({"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr",
                      "socket.getnameinfo"})
_SENDS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})
_LOCK = threading.Lock()
_STATE = {"open_contexts": 0, "hook_installed": False}


class NetworkForbidden(RuntimeError):
    """Something tried to open a connection in mock mode."""


def _refuse(event: str, args: tuple) -> None:
    if not _STATE["open_contexts"]:
        return
    if event in _LOOKUPS:
        raise NetworkForbidden(f"mock mode refused {event} for {args[0]!r}")
    if event in _SENDS and args[0].family != getattr(socket, "AF_UNIX", None):
        raise NetworkForbidden(f"mock mode refused {event} to {args[1]!r}")


@contextmanager
def network_forbidden() -> Iterator[None]:
    """A context in which opening a connection raises ``NetworkForbidden``, in every thread.

    An audit hook sees each Python socket call, however a library reached it. A
    child process and a C library with its own sockets are outside its reach.
    """
    with _LOCK:
        if not _STATE["hook_installed"]:
            sys.addaudithook(_refuse)
            _STATE["hook_installed"] = True
        _STATE["open_contexts"] += 1
    try:
        yield
    finally:
        with _LOCK:
            _STATE["open_contexts"] -= 1
