"""What the Prompter's calls cost when another family writes an audit's prompts.

An audit without a ``prompter_key`` passes through every function unchanged.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_level_records import AuditSizes, HelperRole
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.call_token_assumptions import assumed_call_tokens
from src.family_grid.cell_cost_estimate import CellCostEstimate
from src.family_grid.helper_call_pricing import call_bound_usd, tokens_cost_usd
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.level_shared_lines import shared_lines
from src.family_grid.prompt_template_writing import TEMPLATE_TOKENS
from src.family_grid.prompter_prompt_texts import TEMPLATE_SYSTEM_TEXT, template_user_text

__all__ = ["PROMPTER_ROLES", "prompter_cap_problems", "prompter_plan_lines", "role_family_key",
           "smallest_promptset_cap", "with_prompter_prices"]

PROMPTER_ROLES = (HelperRole.PROMPTER_TEMPLATES, HelperRole.PROMPTER_CUES)
#: What a cap adds to its estimate.
CAP_MARGIN = 1.15


def role_family_key(cell: AuditCell, role: HelperRole) -> str:
    """The family that answers one role of an audit."""
    if role is HelperRole.JUDGE:
        return cell.stage_family_key(AuditStage.JUDGE)
    return cell.stage_family_key(AuditStage.PROMPTSET) if role in PROMPTER_ROLES else cell.family_key


def with_prompter_prices(cell: AuditCell, estimate: CellCostEstimate) -> CellCostEstimate:
    """The estimate with the Prompter's calls at the prices and token counts of its own family."""
    if cell.prompter_key is None:
        return estimate
    prompter, usd = helper_family(cell.prompter_key), dict(estimate.helper_usd)
    for role in PROMPTER_ROLES:
        tokens = assumed_call_tokens(prompter, role)
        usd[role] = estimate.calls[role] * tokens_cost_usd(prompter.live_price, tokens.tokens_in,
                                                           tokens.tokens_out)
    return replace(estimate, helper_usd=usd)


def _promptset_usd(estimate: CellCostEstimate) -> float:
    return sum(estimate.helper_usd[role] for role in PROMPTER_ROLES)


def _template_call_bound(cell: AuditCell, sizes: AuditSizes) -> float:
    """What the ledger holds before the first call for templates, the Prompter's dearest."""
    shared = shared_lines(audited_target(cell.target_key), cell.level)
    return call_bound_usd(helper_family(cell.prompter_key).live_price, HelperRequest(
        "templates_1", HelperRole.PROMPTER_TEMPLATES, TEMPLATE_SYSTEM_TEXT,
        template_user_text(shared, sizes.templates), TEMPLATE_TOKENS))


def smallest_promptset_cap(cell: AuditCell, estimate: CellCostEstimate,
                           sizes: AuditSizes) -> float:
    """The estimate plus 15%, and room to hold one more call for templates.

    A call is sent only when its largest possible cost still fits under the cap.
    """
    return CAP_MARGIN * _promptset_usd(estimate) + _template_call_bound(cell, sizes)


def prompter_cap_problems(settings: GridSettings,
                          estimates: Mapping[AuditCell, CellCostEstimate]) -> list[str]:
    """Every audit with its own Prompter that the promptset cap could stop. No cap is a
    problem the plan already names."""
    problems = []
    for cell, estimate in estimates.items():
        cap = settings.stage_cap_usd(cell, AuditStage.PROMPTSET)
        if cell.prompter_key is None or cap is None:
            continue
        needed = smallest_promptset_cap(cell, estimate, settings.targets[cell.target_key].sizes)
        if cap < needed:
            problems.append(f"the promptset cap ${cap:.2f} is below the ${needed:.4f} that "
                            f"{cell.cell_id} needs with {cell.prompter_key} as Prompter")
    return problems


def prompter_plan_lines(settings: GridSettings,
                        estimates: Mapping[AuditCell, CellCostEstimate]) -> list[str]:
    """One line per audit whose prompts another model writes, with its price and its cap."""
    lines = []
    for cell, estimate in estimates.items():
        if cell.prompter_key is None or HelperRole.PROMPTER_TEMPLATES not in estimate.calls:
            continue
        sizes = settings.targets[cell.target_key].sizes
        judged = "" if cell.judge_key is None else (
            f"every judge call by {helper_family(cell.judge_key).model_id}, ")
        lines.append(
            f"Prompts of {cell.cell_id}: written by {helper_family(cell.prompter_key).model_id}, "
            f"{judged}every other helper call by {helper_family(cell.family_key).model_id}. Estimate "
            f"${_promptset_usd(estimate):.4f}; one call for templates holds "
            f"${_template_call_bound(cell, sizes):.4f}; the promptset cap must be at least "
            f"${smallest_promptset_cap(cell, estimate, sizes):.4f}.")
    return lines
