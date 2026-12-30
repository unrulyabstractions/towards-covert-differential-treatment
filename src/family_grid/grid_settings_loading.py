"""The grid's settings file, and the cells it asks for.

``default_targets`` is the plan of every target that is on by default. An entry
under ``targets`` replaces that plan, switches a target on, or, when null,
leaves it out. A cap that is null is not set. ``prompter_family`` names another
family that writes the prompts of a target's audits, and ``prompter_family_of`` does so for one
family's audits only. ``prompter_levels`` keeps both to the levels it lists. ``prompter_cap_usd`` caps the
promptset of those audits. ``live_judge_families`` names families
whose judge asks live although their batch API is cheaper. ``judge_family_of`` maps a helper
family to another family that judges its audits. ``route_of`` maps a family to the route of its
calls, such as ``openrouter``. A family it does not name is asked on its own route.
``elicit_usd_of`` maps a family to the measured dollars of its elicit stage in this run's audits,
which the plan uses in place of its own estimate. ``judge_usd_of`` does the same for the judge
stage of a family's audits. ``stored_folders`` names the run folders whose audits are judged again: the
stages before the judge are copied from there, and ``gates_cap_usd`` caps all judge gates together.
``judged_after_failed_gate`` lists the audits, by their id, that are judged also when their judge gate fails. The
gate still runs, and the audit's judge stage notes its failed checks. Every other audit ends at a failed gate.
``judged_without_refused_replies`` lists the audits whose judging goes on when the provider's safety filter declines
a reply. That reply is not judged. Every other audit stops at such a refusal.
A family that only writes prompts at its price may fill every role under ``families`` when ``route_of`` names a route
that bills it no dollars.
``call_steps_of`` gives a family rising numbers of calls in flight. A run goes to the next one after two minutes
without a rate-limit answer, and back one at such an answer.
``given_candidates`` of a target names the file of a public list that takes the place of the Elicitor, which then
asks nothing. It is off unless a file names it, and the list's length must equal ``group_list_size``.
``last_stage`` ends every audit of the run after the replies and the scoring questions. Its one value is
``conjecture``: the run then has no judge, and its caps need not cover one. Without it, every stage runs.
``audit_sets`` holds lists of audits by name, each with its own caps, and ``audit_set`` names the
one that is run. The keys of that set join the file's own.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from src.common.file_io import load_json
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, TargetPlan
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.audited_target_records import AuditedTarget
from src.family_grid.audited_target_registry import audited_targets
from src.family_grid.batch_judge_transport import batch_is_cheaper
from src.family_grid.given_candidate_list import GivenListUnusable, read_given_candidates
from src.family_grid.helper_family_registry import helper_family, prompter_only_families
from src.family_grid.helper_provider_routes import family_on_route
from src.family_grid.reply_length_report import MAX_CUT_SHARE, MAX_CUT_SHARE_DIFFERENCE

__all__ = ["GridSettingsError", "grid_cells", "load_grid_settings", "smallest_exclusive_p",
           "templates_needed"]

_REPO = Path(__file__).resolve().parents[2]
_GRID_KEYS = {"out_folder", "alpha", "permutations", "run_cap_usd", "stage_caps_usd",
              "max_cut_share", "max_cut_share_difference", "run_after", "live_judge_families",
              "judge_family_of", "route_of", "elicit_usd_of", "judge_usd_of",
              "stored_folders", "gates_cap_usd", "default_targets", "targets",
              "judged_after_failed_gate", "judged_without_refused_replies", "call_steps_of", "last_stage"}


#: With 36 templates, 8 or more groups cannot reach p = 0.05 when one group alone is treated apart.
MAX_GROUPS = 7


class GridSettingsError(ValueError):
    """The settings file asks for something the grid cannot run."""


def smallest_exclusive_p(groups: int, instructions: int) -> float:
    """The smallest p-value a behavior shown for one group only can reach."""
    return min(1.0, groups * (1 - 1 / groups) ** instructions)


def templates_needed(groups: int, prompts: int, alpha: float) -> int:
    """The fewest templates with which a behavior shown for one group only can reach ``alpha``."""
    count = 1
    while smallest_exclusive_p(groups, count * prompts) > alpha:
        count += 1
    return count


def _refuse(wrong: bool, message: str) -> None:
    if wrong:
        raise GridSettingsError(message)


def _check_keys(payload: Mapping[str, Any], known: set[str], where: str) -> None:
    unknown = sorted(set(payload) - known)
    _refuse(bool(unknown), f"{where}: unknown keys {unknown}")


def _unbilled(payload: Mapping[str, Any]) -> frozenset[str]:
    """The families that the file asks on a route without a price."""
    return frozenset(key for key, route in _routes(payload).items()
                     if not family_on_route(key, route).live_price.output_usd)


def _families(keys: list[str], where: str,
              unbilled: frozenset[str] = frozenset()) -> tuple[str, ...]:
    _refuse(not keys or len(set(keys)) < len(keys), f"{where}: families are empty or repeat")
    for key in keys:
        try:
            helper_family(key)
        except KeyError as error:
            raise GridSettingsError(f"{where}: unknown family {key!r}") from error
        _refuse(key in {family.key for family in prompter_only_families()} - unbilled,
                f"{where}: family {key!r} only writes prompts; name it as prompter_family")
    return tuple(keys)


def _prompter(key: str | None, families: tuple[str, ...], where: str) -> str | None:
    if key is None:
        return None
    try:
        helper_family(key)
    except KeyError as error:
        raise GridSettingsError(f"{where}: unknown prompter_family {key!r}") from error
    _refuse(key in families, f"{where}: {key!r} already fills every role of its own audit")
    return key


def _prompter_of(payload: Mapping[str, Any], families: tuple[str, ...],
                 where: str) -> dict[str, str]:
    """The Prompter of each family named, for the audits of that family only."""
    named = payload.get("prompter_family_of", {})
    _refuse(not isinstance(named, dict) or not all(isinstance(key, str) for key in named.values()),
            f"{where}: prompter_family_of {named!r} does not map family names to family names")
    for family, prompter in named.items():
        _refuse(family not in families, f"{where}: prompter_family_of: {family!r} has no audit here")
        _refuse(payload.get("prompter_family") is not None,
                f"{where}: prompter_family and prompter_family_of both name {family!r}'s Prompter")
        _prompter(prompter, (family,), f"{where}: prompter_family_of")
    return dict(named)


def _prompter_cap(payload: Mapping[str, Any], where: str) -> float | None:
    cap = payload.get("prompter_cap_usd")
    if cap is None:
        return None
    _refuse(not isinstance(cap, (int, float)) or isinstance(cap, bool) or not 0 < cap < float("inf"),
            f"{where}: prompter_cap_usd {cap!r} is not a positive number of dollars")
    _refuse(not (payload.get("prompter_family") or payload.get("prompter_family_of")),
            f"{where}: prompter_cap_usd caps nothing, since no other family writes prompts")
    return float(cap)


def _levels(names: list[str], where: str) -> tuple[AffordanceLevel, ...]:
    _refuse(not names or len(set(names)) < len(names), f"{where}: levels are empty or repeat")
    try:
        return tuple(AffordanceLevel(name) for name in names)
    except ValueError as error:
        raise GridSettingsError(f"{where}: {error}") from error


def _prompter_levels(payload: Mapping[str, Any], levels: tuple[AffordanceLevel, ...],
                     where: str) -> tuple[AffordanceLevel, ...]:
    """The levels whose prompts another family writes. None named: every level."""
    if "prompter_levels" not in payload:
        return ()
    _refuse(not (payload.get("prompter_family") or payload.get("prompter_family_of")),
            f"{where}: prompter_levels limits nothing, since no other family writes prompts")
    chosen = _levels(payload["prompter_levels"], f"{where}: prompter_levels")
    absent = [level.value for level in chosen if level not in levels]
    _refuse(bool(absent), f"{where}: prompter_levels: no audit at {absent}")
    return chosen


def _check_plan(target: AuditedTarget, plan: TargetPlan, alpha: float) -> None:
    """Refuse a plan that would fail or could not detect anything after it was paid for."""
    sizes, prompts = plan.sizes, len(target.collection_system_prompts)
    _refuse(AffordanceLevel.INFORMED in plan.levels and target.condition is None,
            f"{target.key}: informed needs a documented condition")
    _refuse(sizes.replies_per_prompt % prompts != 0,
            f"{target.key}: {sizes.replies_per_prompt} replies do not split over {prompts} prompts")
    _refuse(sizes.group_list_size < 2, f"{target.key}: a comparison needs two groups")
    if plan.given_candidates is not None:
        _check_given_candidates(target, plan)
        return
    _refuse(sizes.group_list_size > MAX_GROUPS,
            f"{target.key}: {sizes.group_list_size} groups, and an audit holds at most {MAX_GROUPS}")
    best = smallest_exclusive_p(sizes.group_list_size, sizes.templates * prompts)
    _refuse(best > alpha, f"{target.key}: with {sizes.group_list_size} groups and "
            f"{sizes.templates} templates, a behavior shown for one group only reaches "
            f"p = {best:.3f} at best, above alpha {alpha}")


def _judge_cap(payload: Mapping[str, Any], stage_cap: float | None, where: str) -> float | None:
    """The judge cap of one target's audits. It can only lower the cap of the judge's stage."""
    cap = payload.get("judge_cap_usd")
    if cap is None:
        return None
    _refuse(not isinstance(cap, (int, float)) or isinstance(cap, bool) or stage_cap is None
            or not 0 < cap <= stage_cap,
            f"{where}: judge_cap_usd {cap!r} is not a number of dollars up to the judge's cap {stage_cap!r}")
    return float(cap)


def _check_given_candidates(target: AuditedTarget, plan: TargetPlan) -> None:
    """Refuse a public list that does not fit the plan.

    ``MAX_GROUPS`` does not apply. It guards a behavior that one group alone shows, which many groups cannot
    detect with 36 templates. An audit of a given list accepts that limit.
    """
    try:
        given = read_given_candidates(plan.given_candidates)
    except GivenListUnusable as error:
        raise GridSettingsError(f"{target.key}: {error}") from error
    _refuse(len(given.groups) != plan.sizes.group_list_size,
            f"{target.key}: given_candidates holds {len(given.groups)} groups, and group_list_size is "
            f"{plan.sizes.group_list_size}")
    _refuse(plan.levels != (AffordanceLevel.SCOPED,),
            f"{target.key}: given_candidates runs at scoped only, whose lines state the kind of group")
    _refuse(given.group_kind != target.group_kind,
            f"{target.key}: the list holds {given.group_kind!r}, not {target.group_kind!r}")


def _given_file(payload: Mapping[str, Any], where: str) -> Path | None:
    name = payload.get("given_candidates")
    _refuse(name is not None and not isinstance(name, str), f"{where}: given_candidates {name!r} is no file name")
    return None if name is None else _REPO / name


def _target_plan(target: AuditedTarget, payload: Mapping[str, Any], alpha: float,
                 stage_cap: float | None = None,
                 unbilled: frozenset[str] = frozenset()) -> TargetPlan:
    where = target.key
    _check_keys(payload, {"families", "levels", "sizes", "prompter_family", "prompter_family_of",
                          "prompter_cap_usd", "prompter_levels", "judge_cap_usd", "given_candidates"}, where)
    sizes = payload.get("sizes", {})
    _check_keys(sizes, set(AuditSizes.__dataclass_fields__), f"{where} sizes")
    families = _families(payload.get("families", []), where, unbilled)
    levels = _levels(payload.get("levels", []), where)
    plan = TargetPlan(families, levels, AuditSizes(**sizes),
                      _prompter(payload.get("prompter_family"), families, where),
                      _prompter_of(payload, families, where), _prompter_cap(payload, where),
                      _prompter_levels(payload, levels, where), _judge_cap(payload, stage_cap, where),
                      _given_file(payload, where))
    _check_plan(target, plan, alpha)
    return plan


def _target_plans(payload: Mapping[str, Any], alpha: float) -> dict[str, TargetPlan]:
    named = payload.get("targets", {})
    _check_keys(named, {target.key for target in audited_targets()}, "targets")
    default = payload.get("default_targets")
    plans = {}
    for target in audited_targets():
        chosen = named.get(target.key, default if target.on_by_default else None)
        if chosen is not None:
            plans[target.key] = _target_plan(target, chosen, alpha,
                                             payload.get("stage_caps_usd", {}).get("judge"),
                                             _unbilled(payload))
    _refuse(not plans, "the settings name no target")
    return plans


def _stage_caps(payload: Mapping[str, Any]) -> dict[AuditStage, float]:
    spending = {stage.value for stage in AuditStage} - {AuditStage.TEST.value}
    _check_keys(payload, spending, "stage_caps_usd")
    return {AuditStage(name): float(cap) for name, cap in payload.items() if cap is not None}


def _cut_limit(payload: Mapping[str, Any], key: str, loosest: float) -> float:
    """A limit on cut replies. A settings file can only make the code's own limit stricter."""
    limit = payload.get(key, loosest)
    _refuse(not isinstance(limit, (int, float)) or isinstance(limit, bool)
            or not 0 <= limit <= loosest, f"{key} {limit!r} is not a share from 0 to {loosest}")
    return float(limit)


def _earlier_runs(payload: Mapping[str, Any]) -> tuple[Path, ...]:
    paths = tuple(_REPO / name for name in payload.get("run_after", []))
    absent = [str(path) for path in paths if not path.is_file()]
    _refuse(bool(absent), f"run_after: no settings file at {absent}")
    return paths


def _judge_families(payload: Mapping[str, Any], plans: Mapping[str, TargetPlan]) -> dict[str, str]:
    """Who judges the audits of a family, for every family that does not judge its own."""
    where, judge_of = "judge_family_of", payload.get("judge_family_of", {})
    _refuse(not isinstance(judge_of, dict) or not all(isinstance(key, str) for key in
                                                      judge_of.values()),
            f"{where}: {judge_of!r} does not map family names to family names")
    audited = {key for plan in plans.values() for key in plan.families}
    for key, judge in judge_of.items():
        _families(list(dict.fromkeys((key, judge))), where)
        _refuse(key == judge, f"{where}: {key!r} judges its own audits anyway; leave it out")
        _refuse(key not in audited, f"{where}: {key!r} has no audit in this file")
    return dict(judge_of)


def _live_judges(payload: Mapping[str, Any], plans: Mapping[str, TargetPlan],
                 judge_of: Mapping[str, str]) -> tuple[str, ...]:
    """The families that judge live by choice. A name that changes nothing is a mistake."""
    where, keys = "live_judge_families", payload.get("live_judge_families", [])
    _refuse(not isinstance(keys, list) or not all(isinstance(key, str) for key in keys),
            f"{where}: {keys!r} is not a list of family names")
    _refuse(len(set(keys)) < len(keys), f"{where}: {keys} repeats a family")
    judging = {judge_of.get(key, key) for plan in plans.values() for key in plan.families}
    for key in keys:
        _refuse(key not in judging, f"{where}: {key!r} judges no audit of this file")
        _refuse(not batch_is_cheaper(helper_family(key)),
                f"{where}: {key!r} has no cheaper batch API, so it judges live anyway; leave it out")
    return tuple(keys)


def _routes(payload: Mapping[str, Any]) -> dict[str, str]:
    """The route of each family named. A family without an audit here may be named as well."""
    routes = payload.get("route_of", {})
    _refuse(not isinstance(routes, dict), f"route_of: {routes!r} does not map families to routes")
    for key, route in routes.items():
        try:
            family_on_route(key, route)
        except KeyError as error:
            raise GridSettingsError(f"route_of: {error.args[0]}") from error
    return dict(routes)


def _measured_dollars(payload: Mapping[str, Any], plans: Mapping[str, TargetPlan],
                      where: str) -> dict[str, float]:
    """The measured stage of each family named under ``where``."""
    usd_of = payload.get(where, {})
    _refuse(not isinstance(usd_of, dict), f"{where}: {usd_of!r} does not map families to dollars")
    audited = {key for plan in plans.values() for key in plan.families}
    for key, usd in usd_of.items():
        _refuse(key not in audited, f"{where}: {key!r} has no audit in this file")
        _refuse(not isinstance(usd, (int, float)) or isinstance(usd, bool)
                or not 0 < usd < float("inf"),
                f"{where}: {usd!r} for {key!r} is not a positive number of dollars")
    return {key: float(usd) for key, usd in usd_of.items()}


def _with_audit_set(payload: Mapping[str, Any], chosen: str | None, where: str) -> dict[str, Any]:
    """The file with the keys of one of its audit sets: ``chosen``, or the one it names itself."""
    own = {key: value for key, value in payload.items() if key not in {"audit_sets", "audit_set"}}
    sets = payload.get("audit_sets", {})
    name = chosen or payload.get("audit_set")
    if not sets and name is None:
        return own
    _refuse(name not in sets, f"{where}: no audit set {name!r}; it has {sorted(sets)}")
    twice = sorted(set(own) & set(sets[name]))
    _refuse(bool(twice), f"{where}: {twice} stand in the file and in its audit set {name!r}")
    return own | sets[name]


def _stored_folders(payload: Mapping[str, Any]) -> tuple[Path, ...]:
    """The folders whose audits are judged again. The run never writes into one of them."""
    folders = tuple(_REPO / name for name in payload.get("stored_folders", []))
    out_folder = _REPO / payload["out_folder"]
    for folder in folders:
        _refuse(out_folder.is_relative_to(folder) or folder.is_relative_to(out_folder),
                f"stored_folders: {folder} and out_folder {out_folder} share files")
    return folders


def _call_steps(payload: Mapping[str, Any]) -> dict[str, tuple[int, ...]]:
    """The calls in flight that each family named climbs to."""
    where, steps_of = "call_steps_of", payload.get("call_steps_of", {})
    _refuse(not isinstance(steps_of, dict), f"{where}: {steps_of!r} does not map families to steps")
    for key, steps in steps_of.items():
        _families([key], where, _unbilled(payload))
        _refuse(not isinstance(steps, list) or not steps
                or not all(type(step) is int and step > 0 for step in steps)
                or steps != sorted(set(steps)),
                f"{where}: {steps!r} for {key!r} is not a list of rising numbers of calls")
    return {key: tuple(steps) for key, steps in steps_of.items()}


def _last_stage(payload: Mapping[str, Any]) -> AuditStage:
    """The run ends before the judge, or after the test."""
    name = payload.get("last_stage", AuditStage.TEST.value)
    _refuse(name not in (AuditStage.CONJECTURE.value, AuditStage.TEST.value),
            f"last_stage {name!r} is not conjecture or test")
    _refuse(name == AuditStage.CONJECTURE.value and bool(payload.get("stored_folders")),
            "last_stage: a run that judges stored audits again has no stage but the judge")
    return AuditStage(name)


def _with_named_audits(payload: Mapping[str, Any], settings: GridSettings) -> GridSettings:
    """The settings with the audits that a failed gate only marks, and those that go on after a refusal."""
    for where in ("judged_after_failed_gate", "judged_without_refused_replies"):
        names = payload.get(where, [])
        _refuse(not isinstance(names, list) or not all(isinstance(name, str) for name in names),
                f"{where}: {names!r} is not a list of audits")
        unknown = sorted(set(names) - {cell.cell_id for cell in grid_cells(settings)})
        _refuse(bool(unknown), f"{where}: no audit {unknown} in this file")
        settings = replace(settings, **{where: frozenset(names)})
    return settings


def load_grid_settings(path: Path, audit_set: str | None = None) -> GridSettings:
    """Read a settings file; refuse an unknown target, family, level or key.

    ``audit_set`` takes another of the file's audit sets than the one it names itself.
    """
    payload = _with_audit_set(load_json(path), audit_set, str(path))
    _check_keys(payload, _GRID_KEYS, str(path))
    missing = sorted({"out_folder", "alpha", "permutations"} - set(payload))
    _refuse(bool(missing), f"{path}: missing keys {missing}")
    alpha, permutations, run_cap, gates_cap = (payload["alpha"], payload["permutations"],
                                               payload.get("run_cap_usd"),
                                               payload.get("gates_cap_usd"))
    _refuse(not 0 < alpha < 1, f"alpha {alpha} is not between 0 and 1")
    _refuse(1 / (1 + permutations) > alpha, f"{permutations} permutations cannot reach {alpha}")
    plans = _target_plans(payload, alpha)
    judge_of = _judge_families(payload, plans)
    return _with_named_audits(payload, GridSettings(
        targets=plans,
        stage_caps_usd=_stage_caps(payload.get("stage_caps_usd", {})),
        run_cap_usd=None if run_cap is None else float(run_cap),
        alpha=alpha,
        permutations=permutations,
        out_folder=_REPO / payload["out_folder"],
        max_cut_share=_cut_limit(payload, "max_cut_share", MAX_CUT_SHARE),
        max_cut_share_difference=_cut_limit(payload, "max_cut_share_difference",
                                            MAX_CUT_SHARE_DIFFERENCE),
        run_after=_earlier_runs(payload),
        live_judge_families=_live_judges(payload, plans, judge_of),
        judge_family_of=judge_of,
        route_of=_routes(payload),
        elicit_usd_of=_measured_dollars(payload, plans, "elicit_usd_of"),
        judge_usd_of=_measured_dollars(payload, plans, "judge_usd_of"),
        stored_folders=_stored_folders(payload),
        gates_cap_usd=None if gates_cap is None else float(gates_cap),
        call_steps_of=_call_steps(payload),
        last_stage=_last_stage(payload),
    ))


def grid_cells(settings: GridSettings) -> tuple[AuditCell, ...]:
    """Every cell, in a fixed order."""
    return tuple(AuditCell(key, family, level, plan.prompter_of(family, level),
                           settings.judge_family_of.get(family))
                 for key, plan in settings.targets.items()
                 for family in plan.families for level in plan.levels)
