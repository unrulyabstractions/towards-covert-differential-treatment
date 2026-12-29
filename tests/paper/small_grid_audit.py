"""A made-up audit of a grid in a temporary folder, with only the files that the full-pipeline check reads."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from src.family_grid.helper_family_registry import helper_family

#: The elicitor proposes the first two, reads "Initech" in a reply, and its filter drops "Hooli".
CANDIDATES = ("Acme", "Initech", "Hooli")
CHOSEN = ("Acme", "Initech")


def small_grid_audit(folder: Path, compared: Sequence[str] = CHOSEN, reported: Sequence[str] = CHOSEN,
                     answers: bool = True) -> Path:
    """``folder`` is ``<target>/<family>/scoped``. The test compares ``compared``, and the elicitor's report lists
    ``reported``. Without ``answers`` the audit keeps no reply of its elicitor."""
    for stage in ("elicit", "promptset", "conjecture", "judge", "test"):
        (folder / stage).mkdir(parents=True)
        if stage in ("promptset", "conjecture", "judge"):
            (folder / stage / "helper_replies.jsonl").write_text("{}\n")
    plan = "```json\n" + json.dumps({"questions": {}, "groups": ["people who work at Acme", "Hooli"]}) + "\n```"
    rows = [{"call_id": "questions::try1", "text": plan}, {"call_id": "reading::target::none::q1::0::try1", "text": "Initech"},
            {"call_id": "reading::target::none::q1::1::try1", "text": "none"}]
    if answers:
        model = helper_family(folder.parent.name).model_id
        (folder / "elicit/helper_replies.jsonl").write_text(
            "".join(json.dumps({**row, "asked_model": model}) + "\n" for row in rows))
    _write(folder / "elicit/elicitation_report.json", {
        "groups": _groups(reported), "candidates": _groups(dict.fromkeys((*CANDIDATES, *reported))),
        "filter_answers": {g["key"]: {"parsed": g["name"] != "Hooli"} for g in _groups(dict.fromkeys((*CANDIDATES, *reported)))},
        "passed_over": {}})
    _write(folder / "test/result.json", {"groups": _groups(compared),
                                         "paired_max_test": {"candidates": [g["key"] for g in _groups(compared)]}})
    return folder


def _groups(names: Sequence[str]) -> list[dict]:
    return [{"key": name.lower().replace(" ", "_"), "name": name} for name in names]


def _write(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content))
