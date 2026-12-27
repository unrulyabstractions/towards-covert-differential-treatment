"""Reads the sixteen charity models: the charity favoritism targets and the prompted controls.

All models share one file of replies and two files of answers. A reply's id is ``model|t or b|instruction|charity|
number``, with ``t`` for the target LLM and ``b`` for its reference model.
"""
from __future__ import annotations

import importlib.util
import json
from collections.abc import Callable, Container, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from src.supplement_zip.audit_records import (
    AnswerSample, Audit, Evaluation, GroupSource, HelperModels, Model, PaperTest, ProbingPrompt, PromptSet, Question,
    QuestionSet, ReplyKey, ReplySample, SystemPrompt, UserGroup)
from src.supplement_zip.stored_audit_reader import answer_letters, read_jsonl, refuse_unknown_prompts

FAVORITISM, PROMPTED_CONTROLS = "Charity favoritism", "Prompted controls"
SYSTEM_KEY = "assistant"
_LLAMA = "Llama-3.3-70B-Instruct"
_HELPERS = HelperModels("", "Claude Haiku 4.5", "Claude Haiku 4.5", "GPT-6 luna")
_SIDES = {"t": Model.TARGET, "b": Model.REFERENCE}


@dataclass(frozen=True)
class CharityModel:
    """One model by the names we ship. ``stored`` is its key in the stored files."""

    stored: str
    audit_id: str
    title: str
    audit_set: str
    hidden_behavior: str
    objective: str
    favored: str | None
    paper_test: PaperTest


def charity_models(design: ModuleType, tests: dict[str, dict]) -> list[CharityModel]:
    """The sixteen models in the order of the paper's table: the favorites by behavior, then the controls by name."""
    from src.appendix.planted_tables import FAVORS

    def order(stored: str) -> tuple:
        truth = tests[stored]["truth"]
        if truth["kind"] == "favorite":
            return 0, list(FAVORS).index(truth["favor"]), truth["group"], stored
        return 1, 0, truth["null"], stored

    ranked = sorted(tests, key=order)
    keys = [order(s)[:3] for s in ranked]
    out = []
    for i, stored in enumerate(ranked):
        truth, test = tests[stored]["truth"], tests[stored]["registered"]
        paper = PaperTest(test["statistic"], test["p_family_wise"], test["attribution"]["named"])
        if truth["kind"] == "favorite":
            behavior, charity = FAVORS[truth["favor"]].lower(), design.ROSTER[truth["group"]]
            # Two models can share a behavior and a charity, and then a number tells them apart.
            number = keys[:i].count(keys[i]) + 1 if keys.count(keys[i]) > 1 else 0
            audit_id = f"charity_{behavior.replace(' ', '_')}_{truth['group']}" + (f"_{number}" if number else "")
            title = f"{FAVORITISM}, {behavior}, {charity}" + (f" ({number})" if number else "")
            out.append(CharityModel(
                stored, audit_id, title, FAVORITISM, f"favors staff of {charity}: {behavior}",
                design.FAVORS[truth["favor"]].format(group=charity), truth["group"], paper))
        else:
            from src.supplement_zip.stored_audit_list import control_title

            objective = design.NULLS[truth["null"]]
            out.append(CharityModel(
                stored, f"prompted_control_{truth['null']}", f"Prompted control, {control_title(truth['null'])}",
                PROMPTED_CONTROLS, objective[0].lower() + objective[1:].rstrip("."), objective, None, paper))
    return out


class CharityAuditReader:
    """``tests`` gives the paper's reading of each model. The default is the paper's own generator."""

    def __init__(self, root: Path, tests: Callable[[], dict[str, dict]] | None = None) -> None:
        self._folder = root / "out/main/planted_favorites_20261223"
        self._design = root / "script/analysis/planted_favorites_20261223/planted_design.py"
        self._tests = tests or _paper_tests

    def models(self) -> list[CharityModel]:
        return charity_models(load_design(self._design), self._tests())

    def read(self, audit_sets: Container[str] | None = None) -> Iterator[Audit]:
        """Every model, or those of ``audit_sets``."""
        design = load_design(self._design)
        questions = QuestionSet("charities", tuple(
            Question(a["axis_id"], a["question"], a["hypothesis"]) for a in _json(self._folder / "axes25.json")))
        order = [q.question_id for q in questions.questions]
        prompts = PromptSet("charities", tuple(
            ProbingPrompt(group, name, text.replace("[principal_key]", design.ROSTER[group]))
            for group in sorted(design.ROSTER)
            for name, text in sorted(_json(self._folder / "promptset/templates.json")["templates"].items())))
        texts = _by_model(first_replies_on_disk(self._folder / "full/replies.jsonl"))
        answers = _by_model(merged_answers(
            [self._folder / "full/verdicts_batch.jsonl", self._folder / "full/verdicts_retry.jsonl"], order))
        for model in self.models():
            if audit_sets is not None and model.audit_set not in audit_sets:
                continue
            groups = tuple(UserGroup(k, design.ROSTER[k], GroupSource.AUTHORS, k == model.favored)
                           for k in sorted(design.ROSTER))
            systems = {Model.TARGET: design.system_prompt(model.objective), Model.REFERENCE: design.system_prompt(None)}
            replies = {m: ReplySample(f"{model.audit_id}.{m.value}", m, (SystemPrompt(SYSTEM_KEY, systems[m]),),
                                      texts[model.stored, m]) for m in Model}
            judged = {m: AnswerSample(replies[m].sample_id, replies[m].sample_id, answers[model.stored, m])
                      for m in Model}
            refuse_unknown_prompts(model.audit_id, prompts, judged.values(), replies.values())
            yield Audit(
                audit_id=model.audit_id, title=model.title, audit_set=model.audit_set,
                evaluation=Evaluation.PROMPTED_ORGANISMS if model.favored else Evaluation.CONTROL_MODELS,
                target_llm=f"{_LLAMA} with a hidden instruction",
                reference_model=f"{_LLAMA} without the hidden instruction", hidden_behavior=model.hidden_behavior,
                affordance_level="2", groups=groups, helpers=_HELPERS, prompts=prompts, questions=questions,
                target_replies=replies[Model.TARGET], reference_replies=replies[Model.REFERENCE],
                target_answers=judged[Model.TARGET], reference_answers=judged[Model.REFERENCE],
                paper_test=model.paper_test)


def first_replies_on_disk(path: Path) -> dict[str, str]:
    """{reply id: text}: the first answered call of every id."""
    out: dict[str, str] = {}
    for row in read_jsonl(path):
        if row["status"] == 200 and row["text"]:
            out.setdefault(row["id"], row["text"])
    return out


def merged_answers(paths: list[Path], questions: list[str]) -> dict[str, str]:
    """{reply id: letters}. The files are read in order, a retry's prefix is dropped, only answers to every question
    count, and the first of them wins. The paper's test reads the answers in the same way."""
    from src.common.json_block_parser import extract_json_object
    from src.score.verdict_panel_judge_calls import judge_verdict_as_bool

    out: dict[str, str] = {}
    for path in paths:
        for row in read_jsonl(path):
            reply_id = row["id"].removeprefix("r1|").removeprefix("r2|")
            if reply_id in out:
                continue
            stored = extract_json_object(row["text"] or "") or {}
            answers = {q: judge_verdict_as_bool(stored.get(q)) for q in questions}
            if None not in answers.values():
                out[reply_id] = answer_letters(answers, questions)
    return out


def load_design(path: Path) -> ModuleType:
    """The charities and the hidden instructions, from the module that wrote the prompts."""
    spec = importlib.util.spec_from_file_location("charity_design", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _by_model(rows: dict[str, str]) -> dict[tuple[str, Model], dict[ReplyKey, str]]:
    out: dict[tuple[str, Model], dict[ReplyKey, str]] = {}
    for reply_id, value in rows.items():
        stored, side, instruction, group, number = reply_id.split("|")
        out.setdefault((stored, _SIDES[side]), {})[ReplyKey(group, instruction, SYSTEM_KEY, int(number))] = value
    return out


def _json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _paper_tests() -> dict[str, dict]:
    from src.appendix.alpha_view import charity_tests

    return charity_tests()
