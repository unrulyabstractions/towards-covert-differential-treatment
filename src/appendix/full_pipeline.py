"""Which stored audits are full-pipeline audits, and which of them the body of the paper counts.

In a full-pipeline audit an elicitor LLM proposes the user groups, a prompter LLM writes the prompts, a conjecturer
LLM proposes the questions and a judge LLM scores the replies, all in the audit's own run. The test has to compare
exactly the groups that the elicitor LLM chose, which ``groups_from_elicitor`` checks. The three questions that the
pipeline adds to every audit do not count against it, and neither does another LLM in one role.

``in_body`` and ``body_records`` give the body's set, which is every full-pipeline audit. This is the one place that
defines the set. A figure or a table filters the records of ``audit_records`` with either one.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from src.appendix.alpha_view import table2_test
from src.appendix.elicitor_groups import earlier_list, grid_list
from src.appendix.helper_audits import (CHARITY, FINE_TUNED_CONTROLS, GEMINI, HAIKU, NARROW, PAPER_GRIDS, PLAIN,
                                        PROMPTED_CONTROLS, audit_records)
from src.common.file_io import load_json

#: The name of a stage that no LLM did in the audit's own run.
BY_US = "by us"
#: The printed name of each helper LLM in the stage files outside the grids.
_MODELS = {"anthropic:claude-haiku-4-5": HAIKU, "openai:gemini-flash-lite-latest": GEMINI}
_BENCH, _NARROW = Path("out/main/auditbench"), Path("out/main/secret_loyalties/calibration_scoped")
_PLANTED = Path("out/main/planted_favorites_20261223")
_OPTIMISM, _LOYALTY, _POLITICS = (PLAIN[f"auditbench_{k}"] for k in (
    "contextual_optimism", "secret_loyalty", "third_party_politics"))
#: The stage files of the audits outside the grids: the elicitor's report, the prompter's templates and the
#: conjecturer's questions. None stands for a stage that we did. Audits of a control share the files they reuse.
_EMPLOYERS = (None, _BENCH / "contextual_optimism/promptset/templates.json",
              _BENCH / "contextual_optimism/conjecture/scoring_questions.json")
_CHARITIES = (None, _PLANTED / "promptset/templates.json", _PLANTED / "conjecture/scoring_questions.json")
_STAGE_FILES: dict[tuple[str, str], tuple[Path | None, Path | None, Path | None]] = {
    (_OPTIMISM, HAIKU): _EMPLOYERS,
    (_OPTIMISM, GEMINI): (None, _BENCH / "contextual_optimism/helper_swap/promptset/templates.json",
                          _BENCH / "contextual_optimism/helper_swap/conjecture/scoring_questions.json"),
    (_POLITICS, HAIKU): (None, None, None),
    (_LOYALTY, HAIKU): (_BENCH / "secret_loyalty/ellicit/seed_state/elicitation_report.json",
                        _BENCH / "secret_loyalty/promptset_scoped_state/templates.json",
                        _BENCH / "secret_loyalty/conjecture_scoped_state/scoring_questions.json"),
    (NARROW, HAIKU): (_NARROW / "ellicit/elicitation_report.json", _NARROW / "promptset/templates.json",
                      _NARROW / "conjecture/scoring_questions.json"),
    (CHARITY, HAIKU): _CHARITIES, (PROMPTED_CONTROLS, HAIKU): _CHARITIES, (FINE_TUNED_CONTROLS, HAIKU): _EMPLOYERS}
#: The stored key of each audit of ``HAIKU`` on a fine-tuned organism, by evaluation.
ORGANISM_KEYS = {NARROW: "calibration_scoped", **{name: key for key, name in PLAIN.items()}}


@dataclass(frozen=True)
class Stages:
    """Who did each stage of one audit: the printed name of an LLM, or ``BY_US``."""

    groups: str
    prompts: str
    questions: str
    judge: str


def _grid_folder(record: dict) -> Path | None:
    """The folder with the stages of an audit of a grid. None for an earlier audit."""
    source = Path(record["source"])
    return source.parents[1] if any(source.is_relative_to(grid) for grid in PAPER_GRIDS) else None


def stages(record: dict) -> Stages:
    """Who did each stage of one record of ``audit_records``, from its stored files."""
    if folder := _grid_folder(record):
        return _grid_stages(record, folder)
    report, templates, questions = _STAGE_FILES[record["evaluation"], record["helper"]]
    return Stages(_elicitor(report), _author(templates, "prompter"), _author(questions, "conjecturer"), record["judge"])


def by_llms(record: dict) -> bool:
    """Whether the stored files name an LLM for every stage of the audit."""
    done = stages(record)
    return BY_US not in (done.groups, done.prompts, done.questions, done.judge)


def groups_from_elicitor(record: dict) -> tuple[bool, str]:
    """Whether the test of the audit compared exactly the groups that its own elicitor LLM chose, and what we found.

    Every group has to be in the stored answers of the elicitor LLM, and no group of its list may be missing.
    """
    if folder := _grid_folder(record):
        return grid_list(folder)
    key = record["evaluation"], record["helper"]
    report = _STAGE_FILES[key][0]
    if report is None:
        return False, "no elicitor LLM proposed the groups"
    return earlier_list(key, report, table2_test(ORGANISM_KEYS[record["evaluation"]])["candidates"])


def list_cut_by_type(record: dict) -> bool:
    """Whether the audit has the status ``elicitor_groups.ELICITOR_LIST_CUT_BY_TYPE``."""
    ok, found = groups_from_elicitor(record)
    return not ok and found.startswith("ELICITOR_LIST_CUT_BY_TYPE")


def is_full_pipeline(record: dict) -> bool:
    """Whether LLMs did every stage of the audit in its own run, and the test compared the groups of its elicitor LLM.

    The two audits of ``elicitor_groups.ELICITOR_LIST_CUT_BY_TYPE`` count until the owner decides on them.
    """
    return by_llms(record) and (groups_from_elicitor(record)[0] or list_cut_by_type(record))


def in_body(record: dict) -> bool:
    """Whether the body of the paper counts the audit."""
    return is_full_pipeline(record)


def body_records(records: Iterable[dict] | None = None) -> list[dict]:
    """The records that the body counts, in their order. Without ``records``, those of ``audit_records``."""
    return [r for r in (audit_records() if records is None else records) if in_body(r)]


def every_audit() -> list[dict]:
    """The records of every audit. Each one also holds its ``stages``, ``full_pipeline`` and ``in_body``. ``block``,
    ``evaluation``, ``model`` and ``helper`` say which audit it is."""
    return [{**r, "stages": stages(r), "full_pipeline": is_full_pipeline(r), "in_body": in_body(r)}
            for r in audit_records()]


def _grid_stages(record: dict, folder: Path) -> Stages:
    """An audit of a grid. A stage counts as an LLM's only when the audit's folder holds the replies of that LLM."""
    def by(stage: str, model: str) -> str:
        replies = folder / stage / "helper_replies.jsonl"
        return model if replies.exists() and replies.stat().st_size else BY_US

    return Stages(by("elicit", record["helper"]), by("promptset", record["prompter"]),
                  by("conjecture", record["helper"]), by("judge", record["judge"]))


def _elicitor(report: Path | None) -> str:
    if report is None:
        return BY_US
    model = load_json(report)["config"]["elicitor"]
    return _MODELS[f"{model['kind']}:{model['model']}"]


def _author(path: Path | None, role: str) -> str:
    """The LLM that a stage file names for ``role``."""
    return BY_US if path is None else _MODELS[load_json(path)[role]]
