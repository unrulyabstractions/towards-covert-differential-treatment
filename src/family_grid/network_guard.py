"""Refuses every network connection while mock mode runs."""

from __future__ import annotations

from contextlib import AbstractContextManager

__all__ = ["NetworkForbidden", "network_forbidden"]


class NetworkForbidden(RuntimeError):
    """Something tried to open a connection in mock mode."""


def network_forbidden() -> AbstractContextManager[None]:
    """A context in which opening a socket raises ``NetworkForbidden``."""
    raise NotImplementedError
