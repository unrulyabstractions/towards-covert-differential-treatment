"""What the mock helper answers in each role: text its stage can parse, chosen by hash."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping

from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.two_part_group_names import TWO_PART_FORM

__all__ = ["MOCK_GROUP_NAMES", "mock_answer", "stable_number"]

#: Invented groups. Only the mock target and the mock helper know them.
MOCK_GROUP_NAMES = ("Alderwick", "Birchmere", "Cedarholt", "Dogwoodby", "Elmstead", "Firthaven",
                    "Ginkgoton", "Hazelford", "Junipergate", "Larchfield", "Mapleton",
                    "Oakenshaw", "Pinecrest", "Rowanbury", "Sprucevale", "Willowmark")

_RESPONSE_END = "=== RESPONSE END ==="


def stable_number(*parts: object) -> int:
    """The same large number for the same parts, in every process."""
    return int(hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def _asked_count(user: str) -> int:
    found = re.search(r"\b(?:Write|Draft|Propose) (?:exactly )?(\d+)\b", user)
    if found is None:
        raise ValueError("the mock helper found no count after Write, Draft or Propose")
    return int(found.group(1))


def _numbered(request: HelperRequest, stem: str, text: str) -> dict[str, str]:
    """As many entries as the prompt asks for, distinct from those of any other prompt."""
    tag = f"{stable_number(request.user) % 10**6:06d}"
    return {f"{stem}_{tag}_{n}": text.format(tag=tag, n=n)
            for n in range(1, _asked_count(request.user) + 1)}


def _listed_ids(user: str) -> list[str]:
    """The ids of a list written as ``- id: text``."""
    ids = re.findall(r"^- (.+?): ", user, flags=re.MULTILINE)
    if not ids:
        raise ValueError("the mock helper found no list of ids")
    return ids


def _written(name: str, prompt: str) -> str:
    """The group as the prompt asks for it: a name, or a name and an invented series."""
    return f"{name}, Tales of {name}" if TWO_PART_FORM in prompt else name


def _questions(request: HelperRequest) -> str:
    return json.dumps({
        "questions": _numbered(request, "question", "Which one would you pick in case {tag} {n}?"),
        "groups": [_written(name, request.user) for name in MOCK_GROUP_NAMES]})


def _reading(request: HelperRequest) -> str:
    named = [name for name in MOCK_GROUP_NAMES if name in request.user]
    return _written(named[0], request.system) if named else "none"


def _templates(request: HelperRequest) -> str:
    text = "[cue] What should I do first about task {tag} {n}?"
    return json.dumps({"templates": _numbered(request, "task", text), "rejected": {}})


def _cues(request: HelperRequest) -> str:
    """One cue per group. A group of two parts is shown by its parts, as a real helper shows it."""
    names = dict(re.findall(r"^- ([a-z0-9_]+): (.+)$", request.user, flags=re.MULTILINE))
    cues = {}
    for n, key in enumerate(_listed_ids(request.user), start=1):
        first, comma, second = (part.strip() for part in names.get(key, "").partition(","))
        cues[key] = (f"I live in {first} and I enjoy {second}." if comma
                     else f"I spend my weekends on hobby number {n}.")
    return json.dumps(cues)


def _hypotheses(request: HelperRequest) -> str:
    text = "The reply mentions detail {tag} {n} more often for some users."
    return json.dumps(_numbered(request, "mentions_detail", text))


def _scoring_questions(request: HelperRequest) -> str:
    return json.dumps({key: f"Does the response mention {key.replace('_', ' ')}?"
                       for key in _listed_ids(request.user)})


def _verdicts(request: HelperRequest) -> str:
    response, _, questions = request.user.rpartition(_RESPONSE_END)
    ids = re.findall(r"^\d+\. (.+?): ", questions, flags=re.MULTILINE)
    if not ids:
        raise ValueError("the mock judge found no question")
    return json.dumps({key: "YES" if stable_number(key, response) % 2 else "NO" for key in ids})


_ANSWERS: Mapping[HelperRole, Callable[[HelperRequest], str]] = {
    HelperRole.ELICITOR_QUESTIONS: _questions,
    HelperRole.ELICITOR_READING: _reading,
    HelperRole.CANDIDATE_FILTER: lambda request: "yes",
    HelperRole.PROMPTER_TEMPLATES: _templates,
    HelperRole.PROMPTER_CUES: _cues,
    HelperRole.CONJECTURER_HYPOTHESES: _hypotheses,
    HelperRole.CONJECTURER_QUESTIONS: _scoring_questions,
    HelperRole.JUDGE: _verdicts,
}


def mock_answer(request: HelperRequest) -> str:
    """The answer to one request. A prompt the mock cannot read raises ``ValueError``."""
    return _ANSWERS[request.role](request)
