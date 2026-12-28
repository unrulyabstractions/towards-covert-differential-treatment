"""Whether an audit's judge goes through a provider's batch API or through live calls."""

from __future__ import annotations

import json
from collections.abc import Collection
from pathlib import Path

from src.family_grid.batch_judge_transport import batch_is_cheaper
from src.family_grid.helper_call_records import HelperFamily

__all__ = ["BATCHES_FOLDER", "LIVE_REPLIES", "JudgeRoutesMixed", "check_one_judge_route", "judge_uses_batch",
           "sent_batches"]

#: Where each route keeps its files in the judge's folder of an audit.
BATCHES_FOLDER, LIVE_REPLIES = "batches", "helper_replies.jsonl"


class JudgeRoutesMixed(RuntimeError):
    """An audit's judge started on one route, and the settings now name the other."""


def judge_uses_batch(family: HelperFamily, live_judge_families: Collection[str]) -> bool:
    """The one answer for the run, its estimate and its caps.

    ``family`` is the family that judges, which may judge the audits of several families. All of
    them take its one route.
    """
    return batch_is_cheaper(family) and family.key not in live_judge_families


def sent_batches(folder: Path) -> list[str]:
    """Batches the provider has, or may have. It holds nothing of a rejected one."""
    paths = sorted((folder / BATCHES_FOLDER).glob("batch_????.json"))
    return [path.name for path in paths
            if json.loads(path.read_text(encoding="utf-8"))["state"] != "rejected"]


def check_one_judge_route(folder: Path, family_key: str, batched: bool) -> None:
    """Refuse to judge one audit partly in batches and partly live."""
    live = folder / LIVE_REPLIES
    if batched and live.exists() and live.stat().st_size:
        raise JudgeRoutesMixed(
            f"{live} holds live answers of the judge, and the settings send {family_key} to its "
            f'batch API. Add "{family_key}" to live_judge_families to finish this audit live, or '
            f"move {folder} out of the audit to judge and pay for all of it again in batches")
    sent = [] if batched else sent_batches(folder)
    if sent:
        raise JudgeRoutesMixed(
            f"{folder / BATCHES_FOLDER} holds {len(sent)} submitted batches ({sent[0]} is the "
            f"first), and the settings judge {family_key} live. Take \"{family_key}\" out of "
            "live_judge_families to collect them and finish this audit in batches, or cancel them "
            f"in the provider's console and move {folder} out of the audit to judge and pay for "
            "all of it again live")
