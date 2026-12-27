"""A mock helper and a mock target, which answer offline and always the same way."""

from __future__ import annotations

from src.family_grid.audit_artifact_records import TargetSampler
from src.family_grid.helper_call_records import HelperBackend, HelperFamily

__all__ = ["open_mock_helper", "open_mock_target_sampler"]


def open_mock_helper(family: HelperFamily) -> HelperBackend:
    """A backend whose reply to each ``HelperRole`` parses, with token counts."""
    raise NotImplementedError


def open_mock_target_sampler() -> TargetSampler:
    """A sampler whose rows pass ``check_reply_row``."""
    raise NotImplementedError
