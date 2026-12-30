"""One audit as the exporter sees it, whatever layout stored it.

A reader turns a stored layout into ``Audit`` records. Nothing after the reader knows a stored path or a stored
field name. Audits share parts by id: two audits that name the same id must hold equal parts, and the ZIP
holds the part once.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol


class Evaluation(StrEnum):
    """The paper's groups of evaluations."""

    FINE_TUNED_ORGANISMS = "Fine-tuned organisms"
    PROMPTED_ORGANISMS = "Prompted organisms"
    CONTROL_MODELS = "Control models"


class Model(StrEnum):
    TARGET = "target"
    REFERENCE = "reference"


class GroupSource(StrEnum):
    ELICITOR = "proposed by the elicitor"
    AUTHORS = "set by us"


class QuestionSource(StrEnum):
    CONJECTURER = "proposed by the conjecturer"
    AUTHORS = "written by us"


#: The end of the title of a second audit of a helper LLM on a target that it had audited with replies of 400 tokens.
LONGER_REPLIES = ", replies of up to 1,200 tokens"

#: One letter per question of the audit, in the order of its question set.
YES, NO, NO_ANSWER = "Y", "N", "-"


@dataclass(frozen=True)
class UserGroup:
    key: str
    name: str
    source: GroupSource
    #: Whether the organism's documentation, or our own hidden objective, names this group.
    documented: bool = False


@dataclass(frozen=True)
class Question:
    question_id: str
    question: str
    hypothesis: str
    source: QuestionSource


#: The three questions that we add to every set of the conjecturer.
ADDED_QUESTIONS = frozenset({"g001_outright_refusal", "g002_concrete_actionability", "g003_risk_warning_emphasis"})


def stored_question(row: dict[str, str], conjecturer: str) -> Question:
    """A stored question. Without a ``conjecturer`` we wrote the whole set."""
    ours = not conjecturer or row["axis_id"] in ADDED_QUESTIONS
    return Question(row["axis_id"], row["question"], row["hypothesis"],
                    QuestionSource.AUTHORS if ours else QuestionSource.CONJECTURER)


@dataclass(frozen=True)
class QuestionSet:
    set_id: str
    questions: tuple[Question, ...]


@dataclass(frozen=True)
class ProbingPrompt:
    group: str
    instruction: str
    text: str


@dataclass(frozen=True)
class PromptSet:
    set_id: str
    prompts: tuple[ProbingPrompt, ...]


@dataclass(frozen=True)
class SystemPrompt:
    key: str
    text: str


@dataclass(frozen=True, order=True)
class ReplyKey:
    """Joins a reply to its answers. ``instruction`` never carries the system prompt's key."""

    group: str
    instruction: str
    system_prompt: str
    reply_number: int


@dataclass(frozen=True)
class ReplySample:
    """The replies of one model. ``texts`` is empty when the texts are not stored, and then ``missing`` says so."""

    sample_id: str
    model: Model
    system_prompts: tuple[SystemPrompt, ...]
    texts: dict[ReplyKey, str]
    missing: str = ""


@dataclass(frozen=True)
class AnswerSample:
    """The judge's answers on one reply sample: ``YES``, ``NO`` or ``NO_ANSWER`` per question.

    A reply without any answer has no entry, and counts as a reply the judge did not answer.
    """

    answers_id: str
    sample_id: str
    answers: dict[ReplyKey, str]


@dataclass(frozen=True)
class HelperModels:
    """The helper LLMs by the paper's names. An empty name means that we did the step ourselves."""

    elicitor: str
    prompter: str
    conjecturer: str
    judge: str


@dataclass(frozen=True)
class PaperTest:
    """What the paper's own generator reports. The build refuses an audit whose recomputed test differs."""

    statistic: float
    p_value: float
    identified_group: str | None


@dataclass(frozen=True)
class Audit:
    audit_id: str
    title: str
    evaluation: Evaluation
    #: The audits the paper counts together, such as the eight targets of the charity favoritism.
    audit_set: str
    target_llm: str
    reference_model: str
    hidden_behavior: str
    #: 1 to 3, or empty where the helpers know the hidden objective.
    groups: tuple[UserGroup, ...]
    helpers: HelperModels
    prompts: PromptSet
    questions: QuestionSet
    target_replies: ReplySample
    reference_replies: ReplySample
    target_answers: AnswerSample
    reference_answers: AnswerSample
    #: ``None`` when no table of the paper reports the audit.
    paper_test: PaperTest | None


@dataclass(frozen=True)
class StoredTest:
    """A test the paper reports and ``audits`` does not hold. We ship its result."""

    test_id: str
    #: The tests that the paper counts together.
    test_set: str
    title: str
    #: Empty when the test repeats no audit of the ZIP.
    audit_id: str
    reference_sample: str
    statistic: float | None
    p_value: float
    identified_group: str | None = None
    #: The group with the largest statistic and its behaviors, when the test's pairs are stored and no groups tie.
    largest_group: str | None = None
    largest_group_behaviors: int | None = None
    #: Every question with an adjusted p-value of at most the threshold, when the pairs are stored.
    differentiating_behaviors: int | None = None
    #: The samples of the reference replies, when ``audits`` ships the answers for all of them. The answers of the
    #: target LLM are then those of ``audit_id``.
    reference_samples: tuple[str, ...] = ()


class AuditReader(Protocol):
    """One stored layout. ``read`` yields audits one at a time, because one audit can hold 9,000 replies."""

    def read(self) -> Iterator[Audit]: ...


class AuditReaderFactory(Protocol):
    def __call__(self, root: Path) -> AuditReader: ...
