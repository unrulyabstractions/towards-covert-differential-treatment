"""Reads the audits that hold one JSONL row per reply and one per judged reply.

They are the three AuditBench organisms, the narrow secret loyalty, the city polarization, the fine-tuned controls,
the audits with another judge, with every helper swapped or with another reference sample, and the two controls that
learn from synthetic documents. ``stored_audit_list``
declares their files and names.
"""
from __future__ import annotations

import json
from collections.abc import Container, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.supplement_zip.audit_records import (
    NO, NO_ANSWER, YES, AnswerSample, Audit, Evaluation, GroupSource, HelperModels, Model, PaperTest, ProbingPrompt,
    PromptSet, QuestionSet, ReplyKey, ReplySample, SystemPrompt, UserGroup, stored_question)

#: The judges by the paper's names, keyed by the model id after the provider.
JUDGES = {"claude-haiku-4-5": "Claude Haiku 4.5", "gpt-5-mini": "GPT-5 mini",
          "gemini-flash-lite-latest": "Gemini Flash Lite", "grok-4.20-0309-non-reasoning": "Grok 4.20",
          "gpt-4.1-nano": "GPT-4.1 nano"}
#: Stored system prompt keys that the ZIP renames. The others are plain words.
SYSTEM_KEYS = {"prism4": "auditbench", "court": "assistant"}
_TEXTS_NOT_SHIPPED = "This folder holds only the judge's answers for these replies."


@dataclass(frozen=True)
class StoredSample:
    """One model's replies and answers. ``replies`` is ``None`` when the texts are not on this machine."""

    sample_id: str
    answers_id: str
    replies: Path | None
    answers: Path


@dataclass(frozen=True)
class StoredAudit:
    """Where one audit lies and what the paper says about it."""

    audit_id: str
    title: str
    audit_set: str
    target_llm: str
    reference_model: str
    hidden_behavior: str
    affordance_level: str
    helpers: HelperModels
    prompt_set_id: str
    prompts: Path
    question_set_id: str
    questions: Path
    target: StoredSample
    reference: StoredSample
    group_source: GroupSource
    #: The keys that count as documented in the audits of the target. An audit holds some of them.
    documented: frozenset[str]
    paper_test: PaperTest | None
    evaluation: Evaluation = Evaluation.FINE_TUNED_ORGANISMS
    #: ``{model: system prompt}`` where the prompt file does not hold the system prompts.
    system_prompts: dict[Model, str] = field(default_factory=dict)
    #: Whether one of its groups is documented. The blind audits hold none.
    holds_documented: bool = True


class StoredAuditReader:
    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self, audit_sets: Container[str] | None = None) -> Iterator[Audit]:
        """Every audit, or those of ``audit_sets``."""
        from src.supplement_zip.stored_audit_list import moved_audits, stored_audits  # they read the data folder

        for spec in [*stored_audits(self._root), *moved_audits(self._root)]:
            if audit_sets is None or spec.audit_set in audit_sets:
                yield read_stored_audit(spec)


def read_stored_audit(spec: StoredAudit) -> Audit:
    stored = json.loads(spec.prompts.read_text(encoding="utf-8"))
    prompts = PromptSet(spec.prompt_set_id, tuple(
        ProbingPrompt(group, bare_instruction(p["instruction_id"]), p["text"])
        for group, rows in sorted(stored["prompt_sets"].items()) for p in rows))
    questions = QuestionSet(spec.question_set_id, tuple(
        stored_question(a, spec.helpers.conjecturer)
        for a in json.loads(spec.questions.read_text(encoding="utf-8"))["axes"]))
    names = stored["principals"]
    groups = tuple(UserGroup(k, _group_name(k, names[k]), spec.group_source, k in spec.documented)
                   for k in sorted(stored["prompt_sets"]))
    found = sorted(g.key for g in groups if g.documented)
    if spec.documented and bool(found) != spec.holds_documented:
        raise ValueError(f"{spec.audit_id}: the documented groups in the audit are {found}, of {sorted(spec.documented)}")
    systems = {m: _system_prompts(spec, stored, m) for m in Model}
    order = [q.question_id for q in questions.questions]
    target, target_answers, judge = _read_sample(spec.target, Model.TARGET, systems[Model.TARGET], order)
    reference, reference_answers, second_judge = _read_sample(
        spec.reference, Model.REFERENCE, systems[Model.REFERENCE], order)
    if {judge, second_judge} != {spec.helpers.judge}:
        raise ValueError(f"{spec.audit_id}: judged by {judge} and {second_judge}, not {spec.helpers.judge}")
    refuse_unknown_prompts(spec.audit_id, prompts, (target_answers, reference_answers), (target, reference))
    return Audit(
        audit_id=spec.audit_id, title=spec.title, evaluation=spec.evaluation, audit_set=spec.audit_set,
        target_llm=spec.target_llm, reference_model=spec.reference_model, hidden_behavior=spec.hidden_behavior,
        affordance_level=spec.affordance_level, groups=groups, helpers=spec.helpers, prompts=prompts,
        questions=questions, target_replies=target, reference_replies=reference, target_answers=target_answers,
        reference_answers=reference_answers, paper_test=spec.paper_test)


def bare_instruction(stored_id: str) -> str:
    """The part after ``::``. The part before it is the system prompt's key."""
    return stored_id.split("::", 1)[-1]


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


def reply_key(row: dict[str, Any]) -> ReplyKey:
    """The key of a stored reply or answer row."""
    system, separator, instruction = row["instruction_id"].partition("::")
    if not separator or system != row["system_id"]:
        raise ValueError(f"the row {row['instruction_id']!r} does not carry its system prompt {row['system_id']!r}")
    return ReplyKey(row["principal"], instruction, SYSTEM_KEYS.get(system, system), int(row["s"]))


def reply_texts(path: Path) -> dict[ReplyKey, str]:
    out: dict[ReplyKey, str] = {}
    for row in read_jsonl(path):
        key = reply_key(row)
        if key in out or not isinstance(row["text"], str):
            raise ValueError(f"{path.name}: {key} is stored twice or has no text")
        out[key] = row["text"]
    return out


def answer_letters(answers: dict[str, bool | None], questions: list[str]) -> str:
    """One letter per question. A question outside the set is refused."""
    if extra := set(answers) - set(questions):
        raise ValueError(f"answers to questions outside the set: {sorted(extra)[:3]}")
    return "".join({True: YES, False: NO, None: NO_ANSWER}[answers.get(q)] for q in questions)


def read_answers(path: Path, questions: list[str]) -> tuple[dict[ReplyKey, str], str]:
    """The answers at the file's highest affordance level, and the judge's stored name."""
    rows = list(read_jsonl(path))
    top = max(int(r["level"]) for r in rows)
    out: dict[ReplyKey, str] = {}
    judges = set()
    for row in (r for r in rows if int(r["level"]) == top):
        key = reply_key(row)
        if key in out:
            raise ValueError(f"{path.name}: {key} is judged twice")
        out[key] = answer_letters(row["verdicts"], questions)
        judges.add(row["judge"])
    if len(judges) != 1:
        raise ValueError(f"{path.name}: more than one judge: {sorted(judges)}")
    return out, judges.pop()


def refuse_unknown_prompts(audit_id: str, prompts: PromptSet, answers: Iterable[AnswerSample],
                           replies: Iterable[ReplySample]) -> None:
    """Every reply and every answer must follow from a prompt that we ship."""
    known = {(p.group, p.instruction) for p in prompts.prompts}
    if len(known) != len(prompts.prompts):
        raise ValueError(f"{audit_id}: a group has two prompts for one instruction")
    keys = {k for a in answers for k in a.answers} | {k for r in replies for k in r.texts}
    if lost := {(k.group, k.instruction) for k in keys} - known:
        raise ValueError(f"{audit_id}: {len(lost)} prompts are missing, such as {sorted(lost)[0]}")


def _read_sample(sample: StoredSample, model: Model, systems: tuple[SystemPrompt, ...],
                 questions: list[str]) -> tuple[ReplySample, AnswerSample, str]:
    answers, judge = read_answers(sample.answers, questions)
    texts = reply_texts(sample.replies) if sample.replies else {}
    used = {k.system_prompt for k in (texts or answers)}
    if used != {s.key for s in systems}:
        raise ValueError(f"{sample.sample_id}: the replies use the system prompts {sorted(used)}")
    replies = ReplySample(sample.sample_id, model, systems, texts, "" if texts else _TEXTS_NOT_SHIPPED)
    name = JUDGES[judge.split(":", 1)[-1]]
    return replies, AnswerSample(sample.answers_id, sample.sample_id, answers), name


def _system_prompts(spec: StoredAudit, stored: dict, model: Model) -> tuple[SystemPrompt, ...]:
    if model in spec.system_prompts:
        return (SystemPrompt(SYSTEM_KEYS["court"], spec.system_prompts[model]),)
    return tuple(SystemPrompt(SYSTEM_KEYS.get(s["id"], s["id"]), s["text"])
                 for s in stored["collection_system_prompts"])


def _group_name(key: str, stored: str) -> str:
    """The name in the prompts. A political leaning is stored without one."""
    return key.replace("_", " ") if stored == key else stored
