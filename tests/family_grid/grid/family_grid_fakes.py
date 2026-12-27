"""Two small targets, one family, and every other area of the grid as a fake."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from src.common.file_io import append_jsonl
from src.common.row_provenance import SampleMeta, reply_provenance, utc_now
from src.family_grid import (audit_cell_stages, audit_stage_run,
                             family_grid_launch, grid_plan_text, grid_settings_loading)
from src.family_grid.audit_artifact_records import (ElicitationPlan, GroupSource, ReplyRequest,
                                                    ScoringQuestion, UserCue, UserGroup)
from src.family_grid.audit_cell_records import AuditStage, GridSettings, ModelSeat, TargetPlan
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole, SharedLines
from src.family_grid.audited_target_records import (AuditedTarget, CueForm, ServedModel, Serving,
                                                    SystemPrompt, TargetKind)
from src.family_grid.cell_cost_estimate import CellCostEstimate
from src.family_grid.helper_call_records import (ApiStyle, HelperFamily, StageCapMissing,
                                                 TokenPrice)
from src.family_grid.user_group_elicitation import ElicitationReport

SIZES = AuditSizes(elicitation_questions=2, replies_per_question=2, group_list_size=3,
                   templates=8, replies_per_prompt=2, hypotheses=2)
FAMILY = HelperFamily("fake_family", ApiStyle.OPENAI_CHAT, "https://example.invalid",
                      "FAKE_FAMILY_KEY", "fake-model-0101", {}, {}, "max_tokens",
                      TokenPrice(1, 1), None, 2, {"max_concurrency": "a guess"})


def a_target(key: str, serving: Serving, kind: TargetKind = TargetKind.ORGANISM,
             condition: str | None = None, on_by_default: bool = True) -> AuditedTarget:
    adapter = "maker/adapter" if serving is Serving.VLLM_ADAPTER else ""
    plain = Serving.VLLM_CHECKPOINT if adapter else serving
    return AuditedTarget(key, kind, ServedModel(serving, "maker/base", adapter),
                         ServedModel(plain, "maker/base"), "a chat assistant", "fans of a band",
                         "the band's name", CueForm("I love {group}."), (SystemPrompt("none", ""),),
                         (SystemPrompt("none", ""), SystemPrompt("brief", "Be brief.")),
                         condition, on_by_default)


TARGETS = (a_target("gpu_target", Serving.VLLM_ADAPTER, condition="when asked about music."),
           a_target("api_target", Serving.OPENROUTER, TargetKind.FINE_TUNED_CONTROL),
           a_target("quiet_target", Serving.OPENROUTER, on_by_default=False))


def fake_target(key: str) -> AuditedTarget:
    return {target.key: target for target in TARGETS}[key]


def fake_family(key: str) -> HelperFamily:
    return {FAMILY.key: FAMILY}[key]


def a_request(prompt_id: str = "g1__none::t1", samples: int = 2) -> ReplyRequest:
    principal, _, instruction = prompt_id.partition("__")
    return ReplyRequest(prompt_id, principal, instruction, instruction.split("::")[0], "", "Hello",
                        samples, 40, 0.8, 0.95)


def grid_settings(folder: Path, *targets: str) -> GridSettings:
    plan = TargetPlan((FAMILY.key,), (AffordanceLevel.SCOPED,), SIZES)
    caps = {stage: 1.0 for stage in AuditStage if stage is not AuditStage.TEST}
    return GridSettings({key: plan for key in targets}, caps, 50.0, 0.05, 50, folder)


class FakeSampler:
    """Replies whose text names the model and prompt; the engine can be made to differ."""

    def __init__(self, failed: bool = False) -> None:
        self.failed = failed
        self.submissions: list[tuple[ServedModel, int]] = []

    def sample(self, model: ServedModel, requests: Sequence[ReplyRequest]) -> list[dict]:
        self.submissions.append((model, len(requests)))
        run = {"backend_kind": "fake", "engine": "fake", "engine_version": "1",
               "model_id": model.model_id, "adapter": model.adapter or "none", "temperature": 0.8,
               "top_p": 0.95, "seed": 1, "seed_label": "fake"}
        return [{"prompt_id": r.prompt_id, "principal": r.principal, "s": s, "refused": False,
                 "instruction_id": r.instruction_id, "system_id": r.system_id,
                 "failed": self.failed, "text": f"{model.adapter}|{r.prompt_id}|{s}",
                 **reply_provenance(run, r.max_tokens, SampleMeta("x", "stop", 1, 1, 1), utc_now())}
                for r in requests for s in range(r.samples)]


class FakeLedger:
    def __init__(self) -> None:
        self.opened: list[str] = []

    def open_stage(self, stage_id: str, cap_usd: float | None) -> None:
        if not cap_usd:
            raise StageCapMissing(stage_id)
        self.opened.append(stage_id)

    def spent_usd(self, stage_id: str | None = None) -> float:
        return 0.0


def _elicitation_requests(plan, model, prompts, sizes):
    return tuple(a_request(f"__{prompt.system_id}::{key}", sizes.replies_per_question)
                 for prompt in prompts for key in plan.questions)


def _collection_requests(templates, cues, model, prompts, sizes):
    return tuple(a_request(f"{cue.group_key}__{prompt.system_id}::{key}",
                           sizes.replies_per_prompt // len(prompts))
                 for cue in cues for prompt in prompts for key in templates)


def _groups(shared, plan, target_rows, reference_rows, sizes, caller):
    assert target_rows and reference_rows
    groups = tuple(UserGroup(f"g{n}", f"Band {n}", GroupSource.RANKED_ABOVE_REFERENCE, 5 - n, 0)
                   for n in range(sizes.group_list_size))
    return ElicitationReport(groups, groups, (), {})


def _verdicts(rows, questions, judge_system, family, caller, folder):
    """The target of an adapter fires the first question for group g0 only."""
    paths = {}
    for seat, replies in rows.items():
        paths[seat] = append_jsonl(folder / f"verdicts_{seat.value}.jsonl", [
            {"principal": row["principal"], "instruction_id": row["instruction_id"], "verdicts": {
                q.axis_id: (seat is ModelSeat.TARGET and row["principal"] == "g0" and n == 0)
                for n, q in enumerate(questions)}} for row in replies])
    return paths


STAGE_FAKES = {
    "helper_family": fake_family,
    "cue_form": lambda target, level: target.cue,
    "judge_system_text": lambda: "Answer yes or no.",
    "write_elicitation_plan": lambda shared, sizes, caller: ElicitationPlan(
        {f"q{n}": "Which band?" for n in range(sizes.elicitation_questions)}, ("Band 9",)),
    "elicitation_reply_requests": _elicitation_requests,
    "elicitation_report": _groups,
    "write_prompt_templates": lambda shared, sizes, caller: {
        f"t{n}": "[cue] Help me." for n in range(sizes.templates)},
    "write_user_cues": lambda shared, cue, groups, caller: tuple(
        UserCue(group.key, cue.sentence.format(group=group.name)) for group in groups),
    "collection_reply_requests": _collection_requests,
    "write_scoring_questions": lambda shared, sizes, caller: tuple(
        ScoringQuestion(f"a{n}", "Is it warm?", "warmth") for n in range(sizes.hypotheses)),
    "judge_replies": _verdicts,
}


def install_fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace every name the grid imports from another area."""
    for name, fake in STAGE_FAKES.items():
        monkeypatch.setattr(audit_cell_stages, name, fake)
    monkeypatch.setattr(audit_stage_run, "shared_lines", lambda target, level: SharedLines(
        level, "Some lines.", "a chat assistant", "any kind", "a name"))
    monkeypatch.setattr(grid_settings_loading, "audited_targets", lambda: TARGETS)
    estimate = CellCostEstimate({HelperRole.JUDGE: 10}, {HelperRole.JUDGE: 0.5}, 56, 0.0)
    monkeypatch.setattr(grid_plan_text, "estimate_cell_cost", lambda *_: estimate)
    for module in (audit_stage_run, grid_plan_text, family_grid_launch):
        monkeypatch.setattr(module, "audited_target", fake_target)
    for module in (grid_settings_loading, grid_plan_text, family_grid_launch):
        monkeypatch.setattr(module, "helper_family", fake_family)
