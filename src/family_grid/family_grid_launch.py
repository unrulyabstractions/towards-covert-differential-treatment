"""The launcher's three modes: plan, mock and run."""

from __future__ import annotations

import fcntl
import os
from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

from src.family_grid.agy_helper_backend import agy_problem, clean_up_on_sigterm
from src.family_grid.api_target_sampler import open_api_target_sampler
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings
from src.family_grid.audit_cell_schedule import advance_cells, progress_text
from src.family_grid.audit_cell_stages import refused_by_the_judge_gate
from src.family_grid.audit_level_records import AuditSizes
from src.family_grid.audit_stage_run import StageServices, work_orders_folder
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.batch_judge_transport import open_batch_caller
from src.family_grid.capped_helper_caller import open_capped_caller
from src.family_grid.claude_code_backend import claude_code_problem
from src.family_grid.elicitor_group_names import GroupsNotFromElicitor, check_stored_group_list
from src.family_grid.gpu_work_order_files import open_work_orders
from src.family_grid.grid_plan_text import cap_problems, cell_estimates, grid_plan_text
from src.family_grid.grid_settings_loading import grid_cells, load_grid_settings
from src.family_grid.helper_call_records import ApiStyle, HelperCaller, SpendLedger, StageCapMissing
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_http_backend import open_helper_backend
from src.family_grid.helper_provider_routes import model_ids_of, routed_family
from src.family_grid.judge_route import (BATCHES_FOLDER, LIVE_REPLIES, check_one_judge_route,
                                         judge_uses_batch)
from src.family_grid.mock_grid_models import open_mock_helper, open_mock_target_sampler
from src.family_grid.network_guard import network_forbidden
from src.family_grid.spend_ledger_file import open_spend_ledger

__all__ = ["COPIED_STAGES", "GridIncomplete", "GridRefused", "check_runnable", "grid_folder_claimed",
           "mock_grid", "plan_grid", "rehearse_judges", "run_grid"]

_MOCK_STAGE_CAP_USD = 1.0
_MOCK_PERMUTATIONS = 200
#: The launcher of the GPU boxes keeps its registries and captures inside the grid's folder.
_BOXES_FOLDER = "gpu_boxes"
#: The stages that a run which judges stored audits again takes from them.
COPIED_STAGES = (AuditStage.ELICIT, AuditStage.PROMPTSET, AuditStage.COLLECT, AuditStage.CONJECTURE)


class GridRefused(RuntimeError):
    """The grid did not start, and nothing was called."""


class GridIncomplete(RuntimeError):
    """At least one audit failed. The others went as far as they could."""


def plan_grid(settings: GridSettings) -> str:
    """Cells, calls and dollars per family and target, as text. Calls nothing."""
    return grid_plan_text(settings)


def _mock_sizes(target_key: str) -> AuditSizes:
    """The smallest sizes that still run every stage of this target."""
    target = audited_target(target_key)
    return AuditSizes(elicitation_questions=2, replies_per_question=2, proposed_groups=4,
                      group_list_size=3, templates=4,
                      replies_per_prompt=len(target.collection_system_prompts), hypotheses=4)


def _mock_settings(settings: GridSettings, folder: Path) -> GridSettings:
    plans = {key: replace(plan, sizes=_mock_sizes(key) if plan.given_candidates is None else replace(
                 _mock_sizes(key), group_list_size=plan.sizes.group_list_size), prompter_cap_usd=None,
                          judge_cap_usd=None)
             for key, plan in settings.targets.items()}
    caps = {stage: _MOCK_STAGE_CAP_USD for stage in AuditStage}
    return replace(settings, targets=plans, stage_caps_usd=caps, out_folder=folder,
                   permutations=_MOCK_PERMUTATIONS,
                   run_cap_usd=_MOCK_STAGE_CAP_USD * len(caps) * len(grid_cells(settings)))


def _mock_services(ledger: SpendLedger, route_of: Mapping[str, str]) -> StageServices:
    sampler = open_mock_target_sampler()

    def open_caller(cell: AuditCell, stage: AuditStage, folder: Path) -> HelperCaller:
        return open_capped_caller(
            open_mock_helper(routed_family(helper_family(cell.stage_family_key(stage)), route_of)),
            ledger,
            cell.stage_id(stage), folder / "helper_replies.jsonl")

    return StageServices(ledger, open_caller, lambda model, stage_id: sampler,
                         needs_judge_gate=False)


def _live_services(ledger: SpendLedger,
                   live_judge_families: tuple[str, ...] = (),
                   route_of: Mapping[str, str] = MappingProxyType({}),
                   call_steps_of: Mapping[str, tuple[int, ...]] = MappingProxyType({}),
                   judged_without_refused_replies: frozenset[str] = frozenset()) -> StageServices:
    def open_caller(cell: AuditCell, stage: AuditStage, folder: Path) -> HelperCaller:
        family = routed_family(helper_family(cell.stage_family_key(stage)), route_of)
        if steps := call_steps_of.get(family.key):
            family = replace(family, call_steps=steps, max_concurrency=steps[-1])
        if stage is AuditStage.JUDGE:
            batched = judge_uses_batch(family, live_judge_families)
            check_one_judge_route(folder, family.key, batched)
            if batched:
                return open_batch_caller(family, ledger, cell.stage_id(stage),
                                         folder / BATCHES_FOLDER)
        return open_capped_caller(
            open_helper_backend(family), ledger, cell.stage_id(stage), folder / LIVE_REPLIES,
            stage is AuditStage.JUDGE and cell.cell_id in judged_without_refused_replies)

    def open_sampler(model: ServedModel, stage_id: str):
        if model.serving is Serving.OPENROUTER:
            return open_api_target_sampler(ledger, stage_id)
        return None

    return StageServices(ledger, open_caller, open_sampler)


@contextmanager
def _claimed(folder: Path) -> Iterator[None]:
    """Hold a grid's folder alone; refuse one that holds something else."""
    lock = folder / "grid.lock"
    foreign = folder.exists() and any(path.name != _BOXES_FOLDER for path in folder.iterdir())
    if foreign and not lock.exists():
        raise GridRefused(f"{folder} holds files that no grid wrote")
    folder.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise GridRefused(f"another launcher works in {folder}") from error
        yield


def check_runnable(settings: GridSettings) -> None:
    """Raise what ``run_grid`` would raise before its first call."""
    _check_runnable(settings)


def grid_folder_claimed(folder: Path) -> AbstractContextManager[None]:
    """Hold a grid's folder alone, as a run does."""
    return _claimed(folder)


def _advance_all(settings: GridSettings, services: StageServices, wait_hours: float = 0.0) -> str:
    progress = advance_cells(grid_cells(settings), settings, services, wait_hours)
    waiting = len(open_work_orders(work_orders_folder(settings)))
    text = (f"{progress_text(progress, settings.route_of)}\n{waiting} work orders wait for a GPU box\n"
            f"${services.ledger.spent_usd():.4f} spent under this ledger")
    if any(cell.error for cell in progress):
        raise GridIncomplete(text)
    return text


def mock_grid(settings: GridSettings, folder: Path) -> str:
    """Every cell end to end on mock models at tiny sizes, with the network forbidden."""
    if folder.resolve().is_relative_to(settings.out_folder.resolve()):
        raise GridRefused(f"{folder} is where the real grid writes")
    mock = _mock_settings(settings, folder)
    with network_forbidden(), _claimed(folder):
        ledger = open_spend_ledger(folder / "spend_ledger.jsonl", mock.run_cap_usd)
        return _advance_all(mock, _mock_services(ledger, settings.route_of))


def _asked_families(cell: AuditCell, settings: GridSettings) -> tuple[str, ...]:
    """The families a run asks. Only the judge, when the earlier stages are copies."""
    if settings.stored_folders:
        return (cell.stage_family_key(AuditStage.JUDGE),)
    return cell.family_keys


def _check_stages_copied(settings: GridSettings) -> None:
    """Refuse to judge stored audits again before every earlier stage of each one is copied.

    Without its copy an audit would start over and pay for its first stages.
    """
    if not settings.stored_folders:
        return
    absent = [cell.stage_id(stage) for cell in grid_cells(settings) for stage in COPIED_STAGES
              if not (settings.stage_folder(cell, stage) / "finished.json").exists()]
    if absent:
        raise GridRefused(f"script/family_grid/rejudge_stored_audits.py copies the stored stages "
                          f"first, and these are not in {settings.out_folder}: {absent}")


def rehearse_judges(settings: GridSettings) -> str:
    """The judge and the test of audits whose earlier stages are copied, on a mock judge.

    The calls, the caps and the files are those of a run. The network is forbidden, and no gate is
    asked for, because the mock judge answers by hash and would fail it.
    """
    _check_stages_copied(settings)
    with network_forbidden(), _claimed(settings.out_folder):
        ledger = open_spend_ledger(settings.out_folder / "spend_ledger.jsonl", settings.run_cap_usd)
        return _advance_all(replace(settings, permutations=_MOCK_PERMUTATIONS),
                            _mock_services(ledger, settings.route_of))


def _check_group_lists(settings: GridSettings) -> None:
    """Refuse to start when an audit already holds a user group that its own elicitor LLM never named."""
    problems = []
    for cell in grid_cells(settings):
        if settings.targets[cell.target_key].given_candidates is not None:
            continue  # the elicit stage compares the list with its public source
        try:
            check_stored_group_list(settings.stage_folder(cell, AuditStage.ELICIT),
                                    model_ids_of(helper_family(cell.stage_family_key(AuditStage.ELICIT))))
        except GroupsNotFromElicitor as error:
            problems.append(str(error))
    if problems:
        raise GridRefused("\n".join(problems))


def _check_runnable(settings: GridSettings) -> None:
    problems = cap_problems(settings, cell_estimates(settings))
    if problems:
        raise StageCapMissing("; ".join(problems))
    _check_stages_copied(settings)
    _check_group_lists(settings)
    families = [routed_family(helper_family(key), settings.route_of)
                for cell in grid_cells(settings) for key in _asked_families(cell, settings)]
    if any(family.api_style is ApiStyle.AGY_COMMAND for family in families):
        if problem := agy_problem():
            raise GridRefused(problem)
        clean_up_on_sigterm()
    if any(family.api_style is ApiStyle.CLAUDE_COMMAND for family in families):
        if problem := claude_code_problem():
            raise GridRefused(problem)
    variables = {family.key_variable for family in families} - {""}
    absent = sorted(name for name in variables if not os.environ.get(name, "").strip())
    if absent:
        raise GridRefused(f"these key variables are not set or empty: {absent}")
    _check_earlier_runs(settings)


def _check_earlier_runs(settings: GridSettings) -> None:
    """Refuse to start before every audit of the runs named in ``run_after`` has ended.

    An audit has ended when its test is finished, or when the judge gate failed on it.
    """
    for path in settings.run_after:
        earlier = load_grid_settings(path)
        open_cells = [cell.cell_id for cell in grid_cells(earlier) if not
                      (earlier.stage_folder(cell, AuditStage.TEST) / "finished.json").exists()
                      and not refused_by_the_judge_gate(cell, earlier)]
        if open_cells:
            raise GridRefused(f"{path.name} runs first, and these audits of it have neither a "
                              f"result nor a failed judge gate: {open_cells}")


def run_grid(settings: GridSettings, wait_hours: float = 0.0) -> str:
    """Every runnable stage of every cell; refuses unless the run and every stage have caps.

    For ``wait_hours`` each audit goes on by itself once a GPU box has answered its orders.
    """
    _check_runnable(settings)
    with _claimed(settings.out_folder):
        ledger = open_spend_ledger(settings.out_folder / "spend_ledger.jsonl",
                                   settings.run_cap_usd)
        return _advance_all(settings, _live_services(
            ledger, settings.live_judge_families, settings.route_of, settings.call_steps_of,
            settings.judged_without_refused_replies), wait_hours)
