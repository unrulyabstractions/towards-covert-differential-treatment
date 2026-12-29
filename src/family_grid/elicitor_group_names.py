"""Whether the Elicitor itself wrote the name of every listed user group.

The Elicitor names groups in its plan and in its reading of each reply. The stage keeps both answers, as the model gave
them, in ``helper_replies.jsonl``. A group list whose names are not there came from somebody else.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable
from pathlib import Path

from src.common.file_io import load_json
from src.common.json_block_parser import extract_json_object
from src.family_grid.elicitor_answer_parsing import NO_GROUP, parse_group_name
from src.family_grid.group_name_merging import group_name_alone, normalized_group_name
from src.family_grid.helper_reply_file import answered_by
from src.family_grid.judge_route import LIVE_REPLIES
from src.family_grid.two_part_group_names import canonical_two_part_names

__all__ = ["GroupsNotFromElicitor", "check_stored_group_list", "names_not_from_elicitor"]


class GroupsNotFromElicitor(ValueError):
    """A stored group list holds a name that the Elicitor's stored answers do not hold."""


def _written_names(replies: Path, model_ids: Collection[str]) -> list[str]:
    """Every group name in the stored answers of the Elicitor with one of these ids. No file, no names."""
    data = replies.read_bytes() if replies.exists() else b""
    names: list[str] = []
    for line in data[:data.rfind(b"\n") + 1].splitlines():  # a crash can cut off the last line
        row = json.loads(line)
        if not row.get("text") or not any(answered_by(row, model_id) for model_id in model_ids):
            continue
        call = row["call_id"].partition("::")[0]
        if call == "reading":
            names.append(parse_group_name(row["text"]) or NO_GROUP)
        elif call == "questions":
            proposed = (extract_json_object(row["text"]) or {}).get("groups")
            names += [name for name in proposed or () if isinstance(name, str)]
    return [name for name in names if name != NO_GROUP]


def names_not_from_elicitor(names: Iterable[str], replies: Path, model_ids: Collection[str]) -> list[str]:
    """The names that no stored answer of the Elicitor holds.

    A list writes a name without the people's words in front of it, and one spelling of a group with two parts. Case,
    accents and punctuation do not count.
    """
    written = _written_names(replies, model_ids)
    spellings = {*written, *map(group_name_alone, written), *canonical_two_part_names(written).values()}
    known = {normalized_group_name(name) for name in spellings} - {None}
    return [name for name in names if normalized_group_name(name) not in known]


def check_stored_group_list(folder: Path, model_ids: Collection[str]) -> None:
    """Refuse to reuse a group list in the Elicitor's stage ``folder`` when a name on it is not the Elicitor's.

    A run copies ``groups.json`` from the report when only the report is there, so both files count.
    """
    for name, read in (("groups.json", list), ("elicitation_report.json", lambda report: report["groups"])):
        path = folder / name
        if not path.exists():
            continue
        absent = names_not_from_elicitor((group["name"] for group in read(load_json(path))), folder / LIVE_REPLIES,
                                         model_ids)
        if absent:
            raise GroupsNotFromElicitor(
                f"{path} lists user groups that the elicitor LLM never named: {absent}. Its stored answers are in "
                f"{folder / LIVE_REPLIES}. An audit may only compare groups that its own elicitor LLM named. "
                "script/family_grid/redo_group_list.py sets the list aside, and the next run builds it again.")
