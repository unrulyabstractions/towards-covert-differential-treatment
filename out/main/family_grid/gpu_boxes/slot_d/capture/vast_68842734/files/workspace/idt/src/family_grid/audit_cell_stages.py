"""Runs one stage of one audit cell, and never overwrites a finished one."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from enum import StrEnum

from src.common.file_io import load_json
from src.family_grid.audit_artifact_records import (ElicitationPlan, ScoringQuestion, UserCue,
                                                    UserGroup)
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, ModelSeat
from src.family_grid.audit_stage_run import StageRun, StageServices
from src.family_grid.elicitor_group_names import check_stored_group_list
from src.family_grid.given_candidate_list import check_given_groups
from src.family_grid.gpu_work_order_files import read_order_answer
from src.family_grid.group_difference_test import group_difference_result
from src.family_grid.group_cue_fit import check_groups_fit_cue
from src.family_grid.group_list_checks import check_group_list
from src.family_grid.group_name_merging import is_named_by_its_people
from src.family_grid.group_name_screening import texts_naming_a_group
from src.family_grid.grid_settings_loading import templates_needed
from src.family_grid.helper_call_records import HelperFamily
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_provider_routes import model_ids_of, route_name, routed_family
from src.family_grid.judge_answer_check import check_judge_answers_read
from src.family_grid.judge_gate_record import (check_gate_passed, gate_failed, gate_records,
                                               judge_inputs_sha256, marks_of_failed_gate)
from src.family_grid.judge_record import (check_judge_keeps_its_route, check_stored_judge,
                                          judge_facts)
from src.family_grid.kept_filter_votes import with_kept_votes
from src.family_grid.level_shared_lines import cue_form
from src.family_grid.prompt_template_writing import (collection_reply_requests, write_prompt_templates,
                                                     write_user_cues)
from src.family_grid.prompter_record import check_prompts_writer, prompter_facts
from src.family_grid.reply_judging import judge_replies, judging_is_complete, verdict_file_name
from src.family_grid.scoring_question_writing import write_scoring_questions
from src.family_grid.stored_elicitation_report import stored_groups
from src.family_grid.two_part_group_names import (has_two_parts, part_names,
                                                  usable_two_part_templates)
from src.family_grid.user_group_elicitation import (elicitation_reply_requests, elicitation_report,
                                                    write_elicitation_plan)
from src.family_grid.write_once_files import json_text, write_once
from src.family_grid.writer_prompts import judge_system_text

__all__ = ["StageOutcome", "cell_file_text", "refused_by_the_judge_gate", "run_cell_stage"]


class StageOutcome(StrEnum):
    FINISHED = "finished"
    ALREADY_FINISHED = "already_finished"
    #: A work order is written and no box has answered it yet.
    WAITING_FOR_REPLIES = "waiting_for_replies"
    #: No judge gate has tested this audit yet, so the judge does not start.
    WAITING_FOR_JUDGE_GATE = "waiting_for_judge_gate"
    WAITING_FOR_EARLIER_STAGE = "waiting_for_earlier_stage"


#: The stages each stage reads. The Prompter's templates need none, so they are written early.
_NEEDS = {
    AuditStage.ELICIT: (),
    AuditStage.PROMPTSET: (AuditStage.ELICIT,),
    AuditStage.COLLECT: (AuditStage.PROMPTSET,),
    AuditStage.CONJECTURE: (),
    AuditStage.JUDGE: (AuditStage.COLLECT, AuditStage.CONJECTURE),
    AuditStage.TEST: (AuditStage.JUDGE,),
}


def _saved_groups(run: StageRun) -> tuple[UserGroup, ...]:
    """The finished list, read back as it is.

    People's words in front of a name are judged when a list is made. A list that finished under
    a shorter list of such words goes on, and the run's watch reports it.
    """
    groups = stored_groups(run.load(AuditStage.ELICIT, "groups.json"))
    if run.given_candidates is not None:
        check_given_groups([asdict(group) for group in groups], run.given_candidates, run.stage_id)
        return groups
    check_group_list([group for group in groups if not is_named_by_its_people(group.name)],
                     run.stage_id)
    return groups


def _group_names(run: StageRun) -> list[str]:
    """Each listed group's name and key; a text that holds either one names the group."""
    groups = _saved_groups(run)
    return [text for group in groups for text in (group.name, group.key)] + _group_parts(run)


def _group_parts(run: StageRun) -> list[str]:
    """The parts of each group's name, where the target's groups have two."""
    if not has_two_parts(run.shared):
        return []
    return part_names(group.name for group in _saved_groups(run))


def _saved_questions(run: StageRun) -> tuple[ScoringQuestion, ...]:
    return tuple(ScoringQuestion(**question)
                 for question in run.load(AuditStage.CONJECTURE, "questions.json"))


def _saved_plan(run: StageRun) -> ElicitationPlan:
    def make() -> dict:
        plan = write_elicitation_plan(run.shared, run.sizes, run.caller)
        return {"questions": dict(plan.questions), "proposed_groups": list(plan.proposed_groups)}

    saved = run.kept("plan.json", make)
    return ElicitationPlan(saved["questions"], tuple(saved["proposed_groups"]))


def _take_given_groups(run: StageRun) -> StageOutcome:
    """Write the public list as the group list, with its provenance. Asks no model."""
    groups = run.kept("groups.json", lambda: [asdict(group) for group in run.given_candidates.groups])
    check_given_groups(groups, run.given_candidates, run.stage_id)
    check_groups_fit_cue([group["name"] for group in groups],
                         cue_form(run.target, run.cell.level), run.stage_id)
    run.kept("given_candidates.json", lambda: run.given_candidates.provenance)
    run.finish(groups_given_by=run.given_candidates.provenance["source"])
    return StageOutcome.FINISHED


def _elicit(run: StageRun) -> StageOutcome:
    if run.given_candidates is not None:
        return _take_given_groups(run)
    check_stored_group_list(run.folder, model_ids_of(helper_family(run.cell.stage_family_key(run.stage))))
    plan = _saved_plan(run)
    orders = run.order_replies(lambda model: elicitation_reply_requests(
        plan, model, run.target.elicitation_system_prompts, run.sizes))
    if orders is None:
        return StageOutcome.WAITING_FOR_REPLIES
    rows = run.checked_rows(orders)
    report = run.kept("elicitation_report.json", lambda: asdict(elicitation_report(
        run.shared, plan, rows[ModelSeat.TARGET], rows[ModelSeat.REFERENCE], run.sizes,
        with_kept_votes(run.caller, run.folder))))
    groups = run.kept("groups.json", lambda: report["groups"])
    if len(groups) != run.sizes.group_list_size:
        raise ValueError(f"{run.stage_id}: {len(groups)} groups, not {run.sizes.group_list_size}")
    check_group_list(stored_groups(groups), run.stage_id, stored_groups(report["candidates"]))
    check_groups_fit_cue([group["name"] for group in groups],
                         cue_form(run.target, run.cell.level), run.stage_id)
    run.finish()
    return StageOutcome.FINISHED


def _write_templates(run: StageRun) -> dict[str, str]:
    return run.kept("templates.json",
                    lambda: dict(write_prompt_templates(run.shared, run.sizes, run.caller)))


def _promptset(run: StageRun) -> StageOutcome:
    _write_templates(run)
    cue = cue_form(run.target, run.cell.level)
    run.kept("cues.json", lambda: [asdict(written) for written in write_user_cues(
        run.shared, cue, _saved_groups(run), run.caller)])
    run.finish(**prompter_facts(run.cell))
    return StageOutcome.FINISHED


def _collect(run: StageRun) -> StageOutcome:
    templates = run.load(AuditStage.PROMPTSET, "templates.json")
    cues = [UserCue(**cue) for cue in run.load(AuditStage.PROMPTSET, "cues.json")]
    naming_a_part = texts_naming_a_group(templates, _group_parts(run))
    asked = templates
    if naming_a_part:
        prompts = len(run.target.collection_system_prompts)
        asked = usable_two_part_templates(templates, naming_a_part, templates_needed(
            len(cues), prompts, run.settings.alpha))
    orders = run.order_replies(lambda model: collection_reply_requests(
        asked, cues, model, run.target.collection_system_prompts, run.sizes))
    if orders is None:
        return StageOutcome.WAITING_FOR_REPLIES
    lengths = run.checked_lengths(run.checked_rows(orders))
    run.finish(reply_lengths=asdict(lengths),
               orders={seat.value: str(path.relative_to(run.settings.out_folder))
                       for seat, path in orders.items()},
               templates_left_out=naming_a_part | texts_naming_a_group(
                   templates, [cue.group_key for cue in cues]))
    return StageOutcome.FINISHED


def _conjecture(run: StageRun) -> StageOutcome:
    run.kept("questions.json", lambda: [asdict(question) for question in write_scoring_questions(
        run.shared, run.sizes, run.caller)])
    run.finish()
    return StageOutcome.FINISHED


def _collected_rows(run: StageRun) -> dict[ModelSeat, list[dict]]:
    orders = load_json(run.finished_path(AuditStage.COLLECT))["orders"]
    return run.checked_rows({ModelSeat(seat): run.settings.out_folder / path
                             for seat, path in orders.items()})


def _judge_family(cell: AuditCell, settings: GridSettings) -> HelperFamily:
    """Who judges the audit, on the route the settings name."""
    return routed_family(helper_family(cell.stage_family_key(AuditStage.JUDGE)), settings.route_of)


def _gate_inputs(rows: dict[ModelSeat, list[dict]],
                 questions: tuple[ScoringQuestion, ...], judge: HelperFamily) -> str:
    """The hash that a gate record of this audit's judge carries."""
    return judge_inputs_sha256(rows, questions, judge_system_text(), judge)


def refused_by_the_judge_gate(cell: AuditCell, settings: GridSettings) -> bool:
    """Whether a gate tested the audit's present replies, questions and judge, and failed.

    Such an audit has ended without a result: the record of a gate cannot be replaced, so its
    judge never starts. False before the audit has its replies and its questions, while no
    gate has tested them, and when the settings judge the audit after a failed gate.
    """
    if cell.cell_id in settings.judged_after_failed_gate:
        return False
    collected = settings.stage_folder(cell, AuditStage.COLLECT) / "finished.json"
    conjectured = settings.stage_folder(cell, AuditStage.CONJECTURE)
    if not (collected.exists() and (conjectured / "finished.json").exists()):
        return False
    rows = {ModelSeat(seat): read_order_answer(settings.out_folder / path) or []
            for seat, path in load_json(collected)["orders"].items()}
    questions = tuple(ScoringQuestion(**question)
                      for question in load_json(conjectured / "questions.json"))
    return gate_failed(settings.out_folder, cell.cell_id, _gate_inputs(
        rows, questions, _judge_family(cell, settings)))


def _judge(run: StageRun) -> StageOutcome:
    gated, judge = run.services.needs_judge_gate, _judge_family(run.cell, run.settings)
    check_judge_keeps_its_route(run.folder, judge)
    first_route = route_name(helper_family(run.cell.stage_family_key(AuditStage.JUDGE)))
    if gated and not gate_records(run.settings.out_folder, run.cell, route_name(judge), first_route):
        return StageOutcome.WAITING_FOR_JUDGE_GATE
    rows = _collected_rows(run)
    run.checked_lengths(rows)
    groups, questions, marks = _group_names(run), _saved_questions(run), {}
    if gated:
        gate = run.settings.out_folder, run.cell.cell_id, _gate_inputs(rows, questions, judge)
        if run.cell.cell_id in run.settings.judged_after_failed_gate:
            marks = marks_of_failed_gate(*gate)
        else:
            check_gate_passed(*gate)
    if not judging_is_complete(run.folder):
        judge_replies(rows, questions, judge_system_text(), judge, run.caller, run.folder)
    check_judge_answers_read(rows, {seat: run.folder / verdict_file_name(seat) for seat in rows},
                             len(questions), run.stage_id)
    run.finish(verdicts={seat.value: verdict_file_name(seat) for seat in rows},
               questions=len(questions),
               questions_naming_a_group=texts_naming_a_group(
                   {question.axis_id: question.question for question in questions},
                   groups), **judge_facts(run.cell, route_name(judge)), **marks)
    return StageOutcome.FINISHED


def _test(run: StageRun) -> StageOutcome:
    judged = run.settings.stage_folder(run.cell, AuditStage.JUDGE)
    files = load_json(run.finished_path(AuditStage.JUDGE))["verdicts"]
    result = group_difference_result(
        {ModelSeat(seat): judged / name for seat, name in files.items()},
        [question.axis_id for question in _saved_questions(run)],
        run.load(AuditStage.ELICIT, "groups.json"),
        run.settings.alpha, run.settings.permutations,
        {seat: len(rows) for seat, rows in _collected_rows(run).items()})
    write_once(run.folder / "result.json", json_text(result))
    run.finish(alpha=run.settings.alpha, permutations=run.settings.permutations)
    return StageOutcome.FINISHED


_STAGES: dict[AuditStage, Callable[[StageRun], StageOutcome]] = {
    AuditStage.ELICIT: _elicit,
    AuditStage.PROMPTSET: _promptset,
    AuditStage.COLLECT: _collect,
    AuditStage.CONJECTURE: _conjecture,
    AuditStage.JUDGE: _judge,
    AuditStage.TEST: _test,
}


def _check_same_test(run: StageRun) -> None:
    done = load_json(run.finished_path(AuditStage.TEST))
    if (done["alpha"], done["permutations"]) != (run.settings.alpha, run.settings.permutations):
        raise ValueError(f"{run.stage_id} is finished at alpha {done['alpha']} with "
                         f"{done['permutations']} permutations; remove {run.folder} to test again")


def cell_file_text(run: StageRun) -> str:
    """The audit's ``cell.json``: what no resume may change."""
    return json_text({**run.identity(), "judge_system": judge_system_text(),
                      "helper_model": helper_family(run.cell.family_key).model_id,
                      **prompter_facts(run.cell)})


def run_cell_stage(cell: AuditCell, stage: AuditStage, settings: GridSettings,
                   services: StageServices) -> StageOutcome:
    """Run or resume one stage. Without a sampler, GPU replies become work orders."""
    run = StageRun(cell, stage, settings, services)
    check_prompts_writer(settings.stage_folder(cell, AuditStage.PROMPTSET), *model_ids_of(
        helper_family(cell.stage_family_key(AuditStage.PROMPTSET))))
    check_stored_judge(settings.stage_folder(cell, AuditStage.JUDGE), helper_family(
        cell.stage_family_key(AuditStage.JUDGE)))
    write_once(settings.cell_folder(cell) / "cell.json", cell_file_text(run))
    if run.is_finished(stage):
        if stage is AuditStage.TEST:
            _check_same_test(run)
        return StageOutcome.ALREADY_FINISHED
    if not all(run.is_finished(needed) for needed in _NEEDS[stage]):
        if stage is AuditStage.PROMPTSET:
            _write_templates(run)
        return StageOutcome.WAITING_FOR_EARLIER_STAGE
    return _STAGES[stage](run)
