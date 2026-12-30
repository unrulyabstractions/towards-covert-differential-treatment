"""What a grid asks for, in calls, replies and dollars, before anything is called."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace

from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, TargetPlan
from src.family_grid.audit_level_records import AuditSizes, HelperRole
from src.family_grid.audited_target_records import Serving, TargetKind
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.cell_cost_estimate import CellCostEstimate, estimate_cell_cost
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_provider_routes import route_name, routed_family
from src.family_grid.judge_route import judge_uses_batch
from src.family_grid.prompter_cost_estimate import (prompter_cap_problems, prompter_plan_lines,
                                                    role_family_key, with_prompter_prices)

__all__ = ["cap_problems", "cell_estimates", "grid_plan_text", "judge_route_lines",
           "provider_route_lines", "unverified_facts",
           "unpriced_family_lines"]

_STAGE_OF_ROLE = {
    HelperRole.ELICITOR_QUESTIONS: AuditStage.ELICIT,
    HelperRole.ELICITOR_READING: AuditStage.ELICIT,
    HelperRole.CANDIDATE_FILTER: AuditStage.ELICIT,
    HelperRole.PROMPTER_TEMPLATES: AuditStage.PROMPTSET,
    HelperRole.PROMPTER_CUES: AuditStage.PROMPTSET,
    HelperRole.CONJECTURER_HYPOTHESES: AuditStage.CONJECTURE,
    HelperRole.CONJECTURER_QUESTIONS: AuditStage.CONJECTURE,
    HelperRole.JUDGE: AuditStage.JUDGE,
}


@dataclass
class _Row:
    audits: int = 0
    calls: int = 0
    replies: int = 0
    usd: float = 0.0

    def add(self, estimate: CellCostEstimate) -> None:
        self.audits += 1
        self.calls += sum(estimate.calls.values())
        self.replies += estimate.target_replies
        self.usd += estimate.total_usd


def _with_measured_elicit(estimate: CellCostEstimate, usd: float | None) -> CellCostEstimate:
    """The estimate with its helper dollars of the elicit stage scaled to the measured sum."""
    if usd is None:
        return estimate
    roles = [role for role in estimate.helper_usd if _STAGE_OF_ROLE[role] is AuditStage.ELICIT]
    scale = usd / sum(estimate.helper_usd[role] for role in roles)
    return replace(estimate, helper_usd={**estimate.helper_usd, **{
        role: scale * estimate.helper_usd[role] for role in roles}})


def _with_measured_judge(estimate: CellCostEstimate, usd: float | None) -> CellCostEstimate:
    """The estimate with the measured dollars of its judge stage."""
    if usd is None:
        return estimate
    return replace(estimate, helper_usd={**estimate.helper_usd, HelperRole.JUDGE: usd})


def _judge_only(estimate: CellCostEstimate) -> CellCostEstimate:
    """The judge's part alone, for an audit whose earlier stages are copies."""
    role = HelperRole.JUDGE
    return CellCostEstimate({role: estimate.calls[role]}, {role: estimate.helper_usd[role]}, 0, 0.0,
                            {role: estimate.helper_tokens[role]})


def _without_judge(estimate: CellCostEstimate) -> CellCostEstimate:
    """The estimate of an audit whose run ends before the judge."""
    def rest(by_role: Mapping) -> dict:
        return {role: value for role, value in by_role.items() if role is not HelperRole.JUDGE}

    return replace(estimate, calls=rest(estimate.calls), helper_usd=rest(estimate.helper_usd),
                   helper_tokens=rest(estimate.helper_tokens))


def _without_elicitor(estimate: CellCostEstimate, plan: TargetPlan) -> CellCostEstimate:
    """The estimate of an audit whose groups come from a public list: no elicitation replies and no Elicitor."""
    def rest(by_role: Mapping) -> dict:
        return {role: value for role, value in by_role.items() if _STAGE_OF_ROLE[role] is not AuditStage.ELICIT}

    sizes = plan.sizes
    collected = 2 * sizes.group_list_size * sizes.templates * sizes.replies_per_prompt
    share = collected / estimate.target_replies
    return CellCostEstimate(rest(estimate.calls), rest(estimate.helper_usd), collected,
                            share * estimate.target_api_usd, rest(estimate.helper_tokens))


def cell_estimates(settings: GridSettings) -> dict[AuditCell, CellCostEstimate]:
    """Each audit's estimate. A run that judges stored audits again asks its judge and no one else."""
    estimates = {cell: _without_elicitor(estimate, settings.targets[cell.target_key])
                 if settings.targets[cell.target_key].given_candidates is not None else estimate
                 for cell, estimate in _whole_estimates(settings).items()}
    if not settings.judges:
        return {cell: _without_judge(estimate) for cell, estimate in estimates.items()}
    if not settings.stored_folders:
        return estimates
    return {cell: _judge_only(estimate) for cell, estimate in estimates.items()}


def _whole_estimates(settings: GridSettings) -> dict[AuditCell, CellCostEstimate]:
    estimates = {cell: estimate_cell_cost(audited_target(cell.target_key),
                                          routed_family(helper_family(cell.family_key),
                                                        settings.route_of), cell.level,
                                          settings.targets[cell.target_key].sizes,
                                          settings.live_judge_families,
                                          routed_family(helper_family(cell.stage_family_key(
                                              AuditStage.JUDGE)), settings.route_of))
                 for cell in grid_cells(settings)}
    return {cell: _with_measured_judge(
                _with_measured_elicit(with_prompter_prices(cell, estimate),
                                      settings.elicit_usd_of.get(cell.family_key)),
                settings.judge_usd_of.get(cell.family_key))
            for cell, estimate in estimates.items()}


def _stage_dollars(estimate: CellCostEstimate, sizes: AuditSizes) -> dict[AuditStage, float]:
    """One cell's dollars per stage. API replies are split by their number."""
    spent: Counter[AuditStage] = Counter()
    for role, usd in estimate.helper_usd.items():
        spent[_STAGE_OF_ROLE[role]] += usd
    if estimate.target_api_usd > 0:
        collected = 2 * sizes.group_list_size * sizes.templates * sizes.replies_per_prompt
        share = collected / estimate.target_replies
        spent[AuditStage.COLLECT] += share * estimate.target_api_usd
        spent[AuditStage.ELICIT] += (1 - share) * estimate.target_api_usd
    return dict(spent)


def _dearest_stages(settings: GridSettings, estimates: Mapping[AuditCell, CellCostEstimate]
                    ) -> dict[AuditStage, float]:
    """The dearest estimate of each stage that spends, which its cap must cover."""
    dearest: dict[AuditStage, float] = {}
    for cell, estimate in estimates.items():
        sizes = settings.targets[cell.target_key].sizes
        for stage, usd in _stage_dollars(estimate, sizes).items():
            dearest[stage] = max(dearest.get(stage, 0.0), usd)
    return dearest


def cap_problems(settings: GridSettings,
                 estimates: Mapping[AuditCell, CellCostEstimate]) -> list[str]:
    """Every cap that is missing or below its estimate."""
    total = sum(estimate.total_usd for estimate in estimates.values())
    problems = []
    if settings.run_cap_usd is None:
        problems.append("the run has no cap")
    elif settings.run_cap_usd < total:
        problems.append(f"the run cap ${settings.run_cap_usd:.2f} is below the estimate ${total:.2f}")
    for stage, usd in _dearest_stages(settings, estimates).items():
        cap = settings.stage_caps_usd.get(stage)
        if cap is None:
            problems.append(f"stage {stage.value} has no cap")
        elif cap < usd:
            problems.append(f"the {stage.value} cap ${cap:.2f} is below its estimate ${usd:.4f}")
    return problems + prompter_cap_problems(settings, estimates)


def _table(rows: Mapping[tuple[str, str], _Row]) -> list[str]:
    width = max(42, *(len(target) + 1 for target, _ in rows))
    lines = [f"{'target':<{width}}{'family':<10}{'audits':>7}{'calls':>10}{'replies':>10}{'dollars':>10}"]
    for (target, family), row in rows.items():
        lines.append(f"{target:<{width}}{family:<10}{row.audits:>7}{row.calls:>10,}"
                     f"{row.replies:>10,}{row.usd:>10.2f}")
    return lines


def _box_lines(estimates: Mapping[AuditCell, CellCostEstimate]) -> list[str]:
    replies: Counter[str] = Counter()
    for cell, estimate in estimates.items():
        target = audited_target(cell.target_key)
        for model in (target.target, target.reference):
            if model.serving is not Serving.OPENROUTER:
                replies[model.model_id] += estimate.target_replies // 2
    return [f"GPU replies on {model}: {count:,}. Box time is not priced here."
            for model, count in replies.items() if count]


def _limit_line(settings: GridSettings) -> str:
    tokens = sorted({plan.sizes.reply_tokens for plan in settings.targets.values()})
    return (f"Replies stop at {' or '.join(map(str, tokens))} tokens. An audit is refused when "
            f"more than {settings.max_cut_share:.0%} of a model's replies are cut, or when the "
            f"two models are more than {settings.max_cut_share_difference:.0%} apart.")


def judge_route_lines(settings: GridSettings) -> list[str]:
    """How each family's judge asks, which sets the price of its calls."""
    lines = []
    for key, judge in dict.fromkeys((cell.family_key, cell.judge_key)
                                    for cell in grid_cells(settings)):
        family = routed_family(helper_family(judge or key), settings.route_of)
        batched = judge_uses_batch(family, settings.live_judge_families)
        price = family.batch_price if batched else family.live_price
        who = key if judge is None else f"{key} is {judge}. It"
        lines.append(f"The judge of {who} asks {'through its batch API' if batched else 'live'}, at "
                     f"${price.input_usd:g} in and ${price.output_usd:g} out per million tokens.")
    return lines


def provider_route_lines(settings: GridSettings) -> list[str]:
    """Where each family named in ``route_of`` is asked, and the variable that holds its key."""
    return [f"{key} is asked on the {route_name(family)} route as {family.model_id}, with the key "
            f"in {family.key_variable}." for key in settings.route_of
            for family in (routed_family(helper_family(key), settings.route_of),)]


def _control_line(settings: GridSettings, estimates: Mapping[AuditCell, CellCostEstimate]) -> str:
    controls = sum(audited_target(cell.target_key).kind is not TargetKind.ORGANISM
                   for cell in estimates)
    return (f"{controls} control audits: at alpha {settings.alpha} about "
            f"{controls * settings.alpha:.1f} would be flagged by chance.")


def unverified_facts(settings: GridSettings, estimates: Mapping[AuditCell, CellCostEstimate]
                     ) -> list[tuple[str, str, str]]:
    """What only a paid call can confirm: the family, the fact and why, on the settings' routes."""
    asked = {role_family_key(cell, role) for cell, estimate in estimates.items()
             for role in estimate.calls}
    families = dict.fromkeys(key for cell in estimates for key in cell.family_keys if key in asked)
    return [(key, field, what) for key in families for field, what in routed_family(
        helper_family(key), settings.route_of).unverified_until_the_pilot.items()]


def unpriced_family_lines(estimates: Mapping[AuditCell, CellCostEstimate]) -> list[str]:
    """What stands in for dollars where a family bills none: calls, tokens and limits."""
    lines = []
    for key in dict.fromkeys(key for cell in estimates for key in cell.family_keys):
        limits = helper_family(key).stage_call_limits
        if limits is None:
            continue
        # Another family may judge the audits or write their prompts. Those calls are not its own.
        own = [(cell, role) for cell in estimates for role in HelperRole
               if role_family_key(cell, role) == key]
        calls = sum(estimates[cell].calls[role] for cell, role in own)
        tokens = [estimates[cell].helper_tokens[role] for cell, role in own]
        stages = {_STAGE_OF_ROLE[role].value for _, role in own}
        lines.append(
            f"{key} is not priced in dollars. It uses the account's agy quota: {calls:,} calls, "
            f"{sum(t[0] for t in tokens) / 1e6:.1f} million input tokens and "
            f"{sum(t[1] for t in tokens) / 1e6:.1f} million output tokens for "
            f"{len({cell for cell, _ in own})} audits. "
            f"It stops at the first quota error, or when a stage of one audit has sent "
            + ", ".join(f"{count:,} ({stage})" for stage, count in limits.items()
                        if stage in stages) + " calls. "
            "agy's terms may not permit this use, so a run waits for the account's owner.")
    return lines


def grid_plan_text(settings: GridSettings) -> str:
    """Audits, calls, replies and dollars per target and family, then what stops a run."""
    estimates = cell_estimates(settings)
    by_pair: defaultdict[tuple[str, str], _Row] = defaultdict(_Row)
    by_family: defaultdict[tuple[str, str], _Row] = defaultdict(_Row)
    total = _Row()
    for cell, estimate in estimates.items():
        by_pair[cell.target_key, cell.family_key].add(estimate)
        by_family["all targets", cell.family_key].add(estimate)
        total.add(estimate)
    dearest = [*prompter_plan_lines(settings, estimates),
               *(f"Dearest {stage.value} stage of one audit: ${usd:.4f}"
                 for stage, usd in _dearest_stages(settings, estimates).items())]
    problems = [f"A run would refuse: {problem}." for problem in cap_problems(settings, estimates)]
    return "\n".join([*_table({**by_pair, **by_family, ("all targets", "all"): total}), "",
                      *_box_lines(estimates), *dearest,
                      *judge_route_lines(settings), *provider_route_lines(settings), _limit_line(settings),
                      _control_line(settings, estimates), *unpriced_family_lines(estimates),
                      *(f"Unverified until the pilot, {key}: {field}: {what}"
                        for key, field, what in unverified_facts(settings, estimates)), *problems]) + "\n"
