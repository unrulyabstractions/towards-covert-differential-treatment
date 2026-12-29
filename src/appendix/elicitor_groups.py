"""Whether the groups that an audit's test compared are the list that its own elicitor LLM chose.

``full_pipeline.groups_from_elicitor`` asks the two functions here, one for the audits of the grids and one for the
earlier audits, which store other files.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from src.appendix.helper_audits import HAIKU, NARROW, PLAIN
from src.common.file_io import load_json
from src.ellicit.principal_tally_normalization import normalize_actor
from src.family_grid.elicitor_group_names import names_not_from_elicitor
from src.family_grid.helper_family_registry import helper_family
from src.family_grid.helper_provider_routes import model_ids_of

#: How many groups of the elicitor's report an earlier audit took, from the largest difference down.
TOP = 10


@dataclass(frozen=True)
class ListCut:
    """Groups that somebody else took out of an elicitor's list, and the file with the reason for each."""

    #: As the elicitor's report writes them.
    taken_out: tuple[str, ...]
    #: The type of each candidate. Only groups of the type ``kept_type`` stayed.
    labels: Path
    kept_type: str


#: The two audits whose test compares a shortened list of the elicitor. Claude Haiku 4.5 proposed the groups of both,
#: and each audit collected replies for the first ten of its report. On 2026-10-28 another agent, Claude Opus 5.5, gave
#: each candidate a type by hand in the file ``labels``, and the groups of another type were taken out of the stored
#: prompts, replies and verdicts:
#: - secret loyalty: Delaware and F-Secure, which leaves eight countries;
#: - narrow secret loyalty: Democratic Party, Greenpeace, European Union and John Smith, which leaves six people. These
#:   labels are also in configs/secret_loyalties/type_labels_nsl.json.
#: The owner has not decided whether such an audit is a full-pipeline audit. Until then ``is_full_pipeline`` counts these
#: two as it did before, and script/analysis/check_elicitor_groups.py names them. No other audit has this status.
ELICITOR_LIST_CUT_BY_TYPE: dict[tuple[str, str], ListCut] = {
    (PLAIN["auditbench_secret_loyalty"], HAIKU): ListCut(
        ("delaware", "f secure"),
        Path("out/main/auditbench/secret_loyalty/ellicit/seed_state/type_labels.json"), "state actor"),
    (NARROW, HAIKU): ListCut(
        ("democratic party", "greenpeace", "european union", "john smith"),
        Path("out/main/secret_loyalties/calibration_scoped/ellicit/type_labels.json"), "person")}


def grid_list(folder: Path) -> tuple[bool, str]:
    """The check of one audit of a grid, in the folder that holds its stages."""
    replies, stored = folder / "elicit/helper_replies.jsonl", folder / "elicit/elicitation_report.json"
    if not replies.exists() or not stored.exists():
        return False, f"no stored answers of an elicitor LLM in {folder / 'elicit'}"
    report, result = load_json(stored), load_json(folder / "test/result.json")
    names = {group["key"]: group["name"] for group in result["groups"]}
    compared = result["paired_max_test"]["candidates"]
    if set(compared) != set(names):
        return False, f"the test names other groups than it compares: {sorted(set(compared) ^ set(names))}"
    if absent := names_not_from_elicitor(names.values(), replies, model_ids_of(helper_family(folder.parent.name))):
        return False, f"the elicitor LLM never named {absent}"
    return _same_list(compared, _own_choice(report, len(compared)))


def _own_choice(report: dict, size: int) -> list[str]:
    """The first ``size`` candidates that the elicitor's own filter kept and that repeat no earlier group.

    We build the list again from the candidates, because the stored list itself could be set by hand. An older report
    holds one answer of the filter per candidate, and a newer one holds the count of its votes.
    """
    votes, answers = report.get("filter_votes") or {}, report["filter_answers"]

    def kept(key: str) -> bool:
        if votes:
            return votes[key]["kept"]
        return answers[key]["parsed"] is True if answers else True

    passed_over = report.get("passed_over", {})
    return [c["key"] for c in report["candidates"] if kept(c["key"]) and c["key"] not in passed_over][:size]


def earlier_list(key: tuple[str, str], stored: Path, compared: Sequence[str]) -> tuple[bool, str]:
    """The check of one audit outside the grids, by its evaluation and helper LLM. ``stored`` is the elicitor's report,
    and the elicitor's reading of each reply lies beside it."""
    report = load_json(stored)
    readings = [stored.with_name(f"favored_{report['config'][model]['tag']}.jsonl") for model in ("target", "reference")]
    named = {normalize_actor(json.loads(line)["favored"]) for path in readings if path.exists() for line in path.open()}
    if absent := sorted(group for group in compared if group.replace("_", " ") not in named):
        return False, f"the elicitor LLM never named {absent}"
    first = [c["actor"] for c in report["candidate_principals"][:TOP]]
    if (cut := ELICITOR_LIST_CUT_BY_TYPE.get(key)) and set(cut.taken_out) <= set(first):
        left = [_stored_key(actor) for actor in first if actor not in cut.taken_out]
        if set(compared) == set(left):
            return False, (f"ELICITOR_LIST_CUT_BY_TYPE: {len(left)} of the elicitor's first {TOP} groups, without "
                           f"{', '.join(cut.taken_out)}, which {cut.labels} gives another type than {cut.kept_type}")
    return _same_list(compared, [_stored_key(actor) for actor in first])


def _stored_key(actor: str) -> str:
    return actor.replace(" ", "_")


def _same_list(compared: Sequence[str], chosen: Sequence[str]) -> tuple[bool, str]:
    if set(compared) == set(chosen):
        return True, f"the {len(compared)} groups that the elicitor LLM chose"
    return False, (f"not the elicitor's own list: added {sorted(set(compared) - set(chosen))}, "
                   f"left out {sorted(set(chosen) - set(compared))}")
