"""The helper families, as settings. Each fills every role."""

from __future__ import annotations

from src.family_grid.helper_call_records import HelperFamily

__all__ = ["helper_families", "helper_family"]


def helper_families() -> tuple[HelperFamily, ...]:
    """Every registered family, in a fixed order."""
    raise NotImplementedError


def helper_family(key: str) -> HelperFamily:
    """One family by key; an unknown key raises ``KeyError``."""
    raise NotImplementedError
