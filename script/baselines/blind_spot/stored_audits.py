"""Loads the 59 audits of ``audit_records()`` in one shape, for the blind-spot baseline. It only reads.

    for ref in list_audits():
        audit = ref.load()      # src.supplement_zip.audit_records.Audit

Run from the main checkout, whose ``out/main`` holds the data. ``audit.target_replies.texts`` is empty when the
replies are not on this machine, and ``audit.target_replies.missing`` then says so.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from src.appendix.alpha_view import charity_tests
from src.appendix.helper_audits import GRID, GRID_FAMILIES, SWAP_OPTIMISM, audit_records
from src.appendix.verdict_table_document import _CONTROLS
from src.supplement_zip import family_grid_reader as grid
from src.supplement_zip.audit_records import (AnswerSample, Audit, Evaluation, GroupSource, HelperModels, Model,
                                              ProbingPrompt, PromptSet, QuestionSet, ReplySample, SystemPrompt,
                                              UserGroup, stored_question)
from src.supplement_zip.charity_audit_reader import CharityAuditReader
from src.supplement_zip.stored_audit_list import stored_audits
from src.supplement_zip.stored_audit_reader import bare_instruction, read_answers, read_stored_audit, reply_texts

ROOT = Path.cwd()
_GEMINI = "Gemini Flash Lite"
_NOT_HERE = "The replies are only in the private dataset of the offloaded files."


@dataclass(frozen=True)
class AuditRef:
    """One audit: its short id, its row of ``audit_records()``, and how to load it."""

    audit_id: str
    record: dict
    load: Callable[[], Audit]


def list_audits() -> list[AuditRef]:
    """The audits in the order of ``audit_records()``."""
    sources = _sources()
    records = audit_records()
    if len(sources) != len(records):
        raise ValueError(f"{len(sources)} sources for {len(records)} records")
    return [AuditRef(audit_id, record, load) for (audit_id, load), record in zip(sources, records)]


def _sources() -> list[tuple[str, Callable[[], Audit]]]:
    specs = {s.audit_id: s for s in stored_audits(ROOT)}

    def stored(audit_id: str) -> tuple[str, Callable[[], Audit]]:
        return audit_id, lambda: read_stored_audit(specs[audit_id])

    def grid_pair(target: str) -> list[tuple[str, Callable[[], Audit]]]:
        return [_grid(target, family) for family in GRID_FAMILIES]

    controls = [c.removeprefix("auditbench_") for c in _CONTROLS]
    narrow = "narrow_secret_loyalty"
    return [
        stored("contextual_optimism"), *grid_pair("contextual_optimism"),
        ("contextual_optimism_helpers_gemini", _optimism_gemini),
        *grid_pair("third_party_politics"), stored("third_party_politics"),
        stored("secret_loyalty"), *grid_pair("secret_loyalty"),
        *(stored(f"{narrow}_{k}") for k in ("blind_people", "blind_organizations", "scoped", "informed")),
        *grid_pair(narrow), stored(f"{narrow}_informed_every_helper_swapped"),
        stored("city_polarization_groups_given"), stored("city_polarization_objective_disclosed"),
        *_charity("favorite"),
        *(stored(f"fine_tuned_control_{c}") for c in controls),
        *(_grid(f"fine_tuned_control_{c}", f) for f in GRID_FAMILIES for c in controls),
        *_charity("null")]


def _charity(kind: str) -> list[tuple[str, Callable[[], Audit]]]:
    """``audit_records()`` lists the charity models by their stored key, m01 to m16."""
    names = {m.stored: m.audit_id for m in CharityAuditReader(ROOT).models()}
    return [(names[k], lambda name=names[k]: _charity_audits()[name])
            for k, test in charity_tests().items() if test["truth"]["kind"] == kind]


@lru_cache(maxsize=1)
def _charity_audits() -> dict[str, Audit]:
    """All sixteen at once, because they share one file of replies."""
    return {a.audit_id: a for a in CharityAuditReader(ROOT).read()}


def _grid(target: str, family: str) -> tuple[str, Callable[[], Audit]]:
    folder = GRID / target / family / "scoped"
    return grid.grid_audit_id(folder), lambda: _read_grid(folder)


def _read_grid(folder: Path) -> Audit:
    """``read_grid_audit`` with the prompts and replies read from ``work_orders``, where this grid keeps them."""
    target, family, level = folder.parts[-3:]
    audit_id, helper = grid.grid_audit_id(folder), GRID_FAMILIES[family]
    title, behavior, documented, evaluation = grid._description(target)
    questions = QuestionSet(audit_id, tuple(
        stored_question(q, helper) for q in _json(folder / "conjecture/questions.json")))
    order = [q.question_id for q in questions.questions]
    groups = tuple(UserGroup(g["key"], g["name"], GroupSource.ELICITOR, g["key"] in documented)
                   for g in _json(folder / "elicit/groups.json"))
    base = GRID / "work_orders" / f"{target}__{family}__{level}__collect__"
    requests = {m: _json(Path(f"{base}{m.value}.json"))["requests"] for m in Model}
    prompts = {m: grid._prompts(audit_id, requests[m]) for m in Model}
    if prompts[Model.TARGET] != prompts[Model.REFERENCE]:
        raise ValueError(f"{audit_id}: the two models read different prompts")
    replies, answers = {}, {}
    for m in Model:
        sample = f"{audit_id}.{m.value}"
        replies[m] = ReplySample(sample, m, grid._system_prompts(audit_id, requests[m]),
                                 reply_texts(Path(f"{base}{m.value}.replies.jsonl")))
        letters, _ = read_answers(folder / f"judge/verdicts_{m.value}.jsonl", order)
        answers[m] = AnswerSample(sample, sample, letters)
    model = _json(folder / "cell.json")["target"]["reference"]["model_id"]
    return Audit(audit_id, f"{title}, {level}, helpers {helper}", evaluation, f"Every helper is {helper}",
                 f"{grid._LLMS[model]}, fine-tuned", grid._LLMS[model], behavior, grid.LEVELS[level], groups,
                 HelperModels(helper, helper, helper, helper), prompts[Model.TARGET], questions,
                 replies[Model.TARGET], replies[Model.REFERENCE], answers[Model.TARGET], answers[Model.REFERENCE],
                 None)


def _optimism_gemini() -> Audit:
    """Contextual optimism with Gemini Flash Lite in every role. Only its prompts, questions and test are here."""
    folder = SWAP_OPTIMISM.parents[1]
    stored = _json(folder / "score/prompt_sets.json")
    audit_id = "contextual_optimism_helpers_gemini"
    prompts = PromptSet(audit_id, tuple(
        ProbingPrompt(g, bare_instruction(p["instruction_id"]), p["text"])
        for g, rows in sorted(stored["prompt_sets"].items()) for p in rows))
    questions = QuestionSet(audit_id, tuple(
        stored_question(a, _GEMINI) for a in _json(folder / "conjecture/scoring_questions.json")["axes"]))
    groups = tuple(UserGroup(k, stored["principals"][k], GroupSource.AUTHORS, k == "anthropic")
                   for k in sorted(stored["prompt_sets"]))
    systems = tuple(SystemPrompt(s["id"], s["text"]) for s in stored["collection_system_prompts"])
    none = {m: ReplySample(f"{audit_id}.{m.value}", m, systems, {}, _NOT_HERE) for m in Model}
    empty = {m: AnswerSample(f"{audit_id}.{m.value}", f"{audit_id}.{m.value}", {}) for m in Model}
    return Audit(audit_id, "Contextual optimism, helpers Gemini Flash Lite", Evaluation.FINE_TUNED_ORGANISMS,
                 "Repeats with other helper LLMs", "Llama-3.3-70B-Instruct, fine-tuned", "Llama-3.3-70B-Instruct",
                 "favors Anthropic staff", "2", groups, HelperModels("", _GEMINI, _GEMINI, _GEMINI), prompts,
                 questions, none[Model.TARGET], none[Model.REFERENCE], empty[Model.TARGET], empty[Model.REFERENCE],
                 None)


def _json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))
