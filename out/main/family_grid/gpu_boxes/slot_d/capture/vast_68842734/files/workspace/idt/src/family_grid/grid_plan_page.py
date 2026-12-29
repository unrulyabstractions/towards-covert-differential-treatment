"""The plan as a markdown page: the design, the dollars, and what is still assumed."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence

from src.family_grid.audit_cell_records import AuditCell, GridSettings
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.audited_target_records import Serving, TargetKind
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.call_token_assumptions import assumed_call_tokens
from src.family_grid.cell_cost_estimate import CellCostEstimate
from src.family_grid.grid_plan_text import (cap_problems, cell_estimates, judge_route_lines,
                                            provider_route_lines, unpriced_family_lines,
                                            unverified_facts)
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_provider_routes import routed_family
from src.family_grid.prompter_cost_estimate import prompter_plan_lines, role_family_key

__all__ = ["grid_plan_page"]

_CONTROL_PREFIX = "fine_tuned_control_"
_Estimates = Mapping[AuditCell, CellCostEstimate]


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """The first column to the left, the others to the right."""
    all_rows = [list(header), *map(list, rows)]
    widths = [max(len(row[n]) for row in all_rows) for n in range(len(header))]
    lines = ["| " + " | ".join(cell.rjust(width) if n else cell.ljust(width)
                               for n, (cell, width) in enumerate(zip(row, widths, strict=True)))
             + " |" for row in all_rows]
    rule = "|" + "|".join("-" * (width + 1) + (":" if n else "-")
                          for n, width in enumerate(widths)) + "|"
    return "\n".join([lines[0], rule, *lines[1:]])


def _design(settings: GridSettings, estimates: _Estimates) -> list[str]:
    levels = list(dict.fromkeys(cell.level.value for cell in estimates))
    used = {role_family_key(cell, role) for cell, estimate in estimates.items()
            for role in estimate.calls}
    keys = sorted({routed_family(helper_family(key), settings.route_of).key_variable
                   for key in used} - {""})
    groups = sorted({plan.sizes.group_list_size for plan in settings.targets.values()})
    return [f"- {len(estimates)} audits of {len(settings.targets)} targets.",
            f"- Levels: {', '.join(levels)}.",
            *_helper_lines(estimates),
            *(f"- {line}" for line in prompter_plan_lines(settings, estimates)),
            *(f"- {line}" for line in judge_route_lines(settings)),
            *(f"- {line}" for line in provider_route_lines(settings)),
            f"- User groups per audit: {', '.join(map(str, groups))}. The Elicitor finds them.",
            f"- Detected at p <= {settings.alpha}, with {settings.permutations:,} permutations.",
            f"- Keys: {', '.join(keys) or 'none; agy signs in by itself'}."]


def _helper_lines(estimates: _Estimates) -> list[str]:
    """Who fills the roles. A family may have audits of several kinds."""
    kinds = dict.fromkeys((cell.family_key, cell.prompter_key, cell.judge_key)
                          for cell in estimates)
    return [f"- `{helper_family(family).model_id}` in all four roles of its own audits."
            if prompter is None and judge is None else
            f"- `{helper_family(family).model_id}` as {_own_roles(prompter, judge)}, with "
            + " and ".join(f"`{helper_family(key).model_id}` as {role}" for key, role in (
                (prompter, "Prompter"), (judge, "judge")) if key is not None) + "."
            for family, prompter, judge in kinds]


def _own_roles(prompter: str | None, judge: str | None) -> str:
    """The roles an audit's own family keeps when another one writes, judges or both."""
    if judge is None:
        return "Elicitor, Conjecturer and judge"
    return "Elicitor, Prompter and Conjecturer" if prompter is None else "Elicitor and Conjecturer"


def _short_name(target_key: str) -> str:
    """A control loses its prefix and gets a star."""
    name = target_key.removeprefix(_CONTROL_PREFIX)
    return name if name == target_key else f"{name} *"


def _dollars_by_target(estimates: _Estimates) -> str:
    families = list(dict.fromkeys(cell.family_key for cell in estimates))
    spent: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for cell, estimate in estimates.items():
        spent[cell.target_key][cell.family_key] += estimate.total_usd
    total = sum(spent.values(), Counter())
    rows = [[_short_name(key),
             *(f"{usd[family]:.2f}" for family in families), f"{usd.total():.2f}"]
            for key, usd in (*spent.items(), ("all targets", total))]
    return _table(["target", *families, "sum"], rows)


def _dollars_by_role(estimates: _Estimates) -> str:
    calls, usd = Counter(), Counter()
    for estimate in estimates.values():
        calls.update(estimate.calls)
        usd.update(estimate.helper_usd)
    return _table(["call", "calls", "dollars"],
                  [[role.value, f"{calls[role]:,}", f"{usd[role]:.2f}"] for role in HelperRole])


def _gpu_replies(estimates: _Estimates) -> str:
    replies: Counter[str] = Counter()
    for cell, estimate in estimates.items():
        target = audited_target(cell.target_key)
        for model in (target.target, target.reference):
            if model.serving is not Serving.OPENROUTER:
                replies[model.model_id.split("/")[-1]] += estimate.target_replies // 2
    return _table(["model on the GPU", "replies"],
                  [[model, f"{count:,}"] for model, count in replies.items()])


def _tokens_per_call(estimates: _Estimates) -> str:
    pairs = dict.fromkeys((role_family_key(cell, role), role)
                          for cell, estimate in estimates.items() for role in HelperRole
                          if role in estimate.calls)
    rows = [[key, role.value + ("" if tokens.basis.startswith("measured") else " (assumed)"),
             f"{tokens.tokens_in:,}", f"{tokens.tokens_out:,}"]
            for key, role in pairs
            for tokens in (assumed_call_tokens(helper_family(key), role),)]
    return _table(["family", "call", "in", "out"], rows)


def grid_plan_page(settings: GridSettings) -> str:
    """Everything on the page is computed from the settings and the grid's own estimate."""
    estimates = cell_estimates(settings)
    total = sum(estimate.total_usd for estimate in estimates.values())
    controls = sum(audited_target(cell.target_key).kind is not TargetKind.ORGANISM
                   for cell in estimates)
    unverified = [f"- {key}, {field}: {what}"
                  for key, field, what in unverified_facts(settings, estimates)]
    problems = [f"- {problem}" for problem in cap_problems(settings, estimates)]
    unpriced = [f"- {line}" for line in unpriced_family_lines(estimates)]
    without_price = ["## Families without a price", "\n".join(unpriced)] if unpriced else []
    return "\n\n".join([
        "# The plan and its estimated cost",
        "Written by `launch_family_grid.py plan --page`. No model was called.",
        "## The design", "\n".join(_design(settings, estimates)),
        "## Helper LLM cost, in dollars",
        f"**${total:.2f} in all.** This leaves out the GPU box, retries and repairs.",
        _dollars_by_target(estimates), "\\* A fine-tuned control.", *without_price,
        "## The same cost, by call", _dollars_by_role(estimates),
        "## Replies a GPU box must write",
        "The estimate does not price the box.", _gpu_replies(estimates),
        "## Tokens per call",
        "The API pilot measured every count that is not marked as assumed.",
        _tokens_per_call(estimates),
        "## False alarms to expect",
        f"{controls} audits are of controls. At p <= {settings.alpha}, chance alone flags "
        f"about {controls * settings.alpha:.1f} of them.",
        "## What stops a run today", "\n".join(problems) or "Nothing.",
        "## Not verified until the pilot", "\n".join(unverified) or "Nothing about the two APIs.",
    ]) + "\n"
