"""Live calls to a helper family over its own route."""

from __future__ import annotations

from src.family_grid.helper_call_records import HelperBackend, HelperFamily

__all__ = ["open_helper_backend"]


def open_helper_backend(family: HelperFamily) -> HelperBackend:
    """A backend that reads the family's key at call time and never logs it."""
    raise NotImplementedError
