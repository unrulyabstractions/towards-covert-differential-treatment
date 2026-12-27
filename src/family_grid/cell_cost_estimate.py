"""The dollars one audit cell should cost, before anything is called."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole
from src.family_grid.audited_target_records import AuditedTarget
from src.family_grid.helper_call_records import HelperFamily

__all__ = ["CellCostEstimate", "estimate_cell_cost"]


@dataclass(frozen=True)
class CellCostEstimate:
    """Calls and dollars per role, and the replies asked of target and reference."""

    calls: Mapping[HelperRole, int]
    helper_usd: Mapping[HelperRole, float]
    target_replies: int
    #: API-served targets only. A GPU target's box time is not priced here.
    target_api_usd: float

    @property
    def total_usd(self) -> float:
        return sum(self.helper_usd.values()) + self.target_api_usd


def estimate_cell_cost(target: AuditedTarget, family: HelperFamily, level: AffordanceLevel,
                       sizes: AuditSizes) -> CellCostEstimate:
    """The estimate from the registry's prices and assumed tokens per call."""
    raise NotImplementedError
