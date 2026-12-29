"""Measure Gemini 4 Neon and Carbon through agy on real requests of one stored audit.

    python script/family_grid/pilot_agy_helpers.py --folder <empty folder> --grid-root <out_folder>

It bills no dollars and uses the account's quota: at most 40 calls per model. For each model it
sends one tiny call, 10 elicitation readings, 10 judge calls, one Prompter request and one
Conjecturer request, one after the other, and then 16 other judge calls, 4 at a time. It reads
agy's own quota display before and after each part, and it stops at the first quota error.
``--check`` builds and checks every request and sends none.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import save_json  # noqa: E402
from src.family_grid.agy_helper_backend import find_agy  # noqa: E402
from src.family_grid.audit_cell_records import ModelSeat  # noqa: E402
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, HelperRole  # noqa: E402
from src.family_grid.audited_target_registry import audited_target  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.conjecturer_prompt_texts import (HYPOTHESIS_SYSTEM_TEXT,  # noqa: E402
                                                      hypothesis_user_text)
from src.family_grid.elicitor_answer_parsing import parse_group_name  # noqa: E402
from src.family_grid.elicitor_prompts import elicitor_reading_prompt  # noqa: E402
from src.family_grid.gpu_work_order_files import read_order_answer  # noqa: E402
from src.family_grid.helper_answer_reading import read_json_answer  # noqa: E402
from src.family_grid.helper_call_records import (CapReached, HelperQuotaReached,  # noqa: E402
                                                 HelperReply, HelperRequest)
from src.family_grid.helper_family_registry import helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.judge_gate_sample import read_gate_audit  # noqa: E402
from src.family_grid.level_shared_lines import shared_lines  # noqa: E402
from src.family_grid.neutral_question_keys import read_keyed_answer  # noqa: E402
from src.family_grid.pilot_run_folder import keep_raw_payloads  # noqa: E402
from src.family_grid.prompt_template_writing import (TEMPLATE_TOKENS,  # noqa: E402
                                                     _is_usable_template)
from src.family_grid.prompter_prompt_texts import (CUE_PLACEHOLDER, TEMPLATE_SYSTEM_TEXT,  # noqa: E402
                                                   template_user_text)
from src.promptset.template_reply_screening import split_prompter_reply  # noqa: E402
from src.family_grid.reply_judging import first_judge_calls  # noqa: E402
from src.family_grid.scoring_question_writing import (ANSWER_TOKENS, HYPOTHESES_PER_CALL,  # noqa: E402
                                                      _named_texts)
from src.family_grid.spend_ledger_file import open_spend_ledger  # noqa: E402
from src.family_grid.user_group_elicitation import READING_TOKENS  # noqa: E402
from src.family_grid.writer_prompts import judge_system_text  # noqa: E402

CALLS_PER_MODEL = 40
READINGS, JUDGE_CALLS, PARALLEL_CALLS, AT_ONCE = 10, 10, 16, 4
#: An email address, a home folder or a repository's name must not leave this machine.
PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.\w+|/Users/|/home/|towards-cdt|unruly", re.IGNORECASE)


@dataclasses.dataclass(frozen=True)
class Asked:
    """One request, how the launcher reads its answer, and what the audit's own helper said."""

    request: HelperRequest
    #: What the launcher's parser found: (usable parts, parts asked for, the answer itself).
    read: Callable[[HelperReply], tuple[int, int, object]]
    stored: str | None = None


def _may_leave(text: str, more: re.Pattern | None) -> bool:
    return not PERSONAL.search(text) and not (more and more.search(text))


def _readings(cell: Path, orders: Path, shared, more) -> list[Asked]:
    asked, stored = [], _stored_answers(cell / "elicit" / "helper_replies.jsonl")
    name = "__".join((*cell.parts[-3:], "elicit"))
    for seat in ModelSeat:
        order = orders / f"{name}__{seat.value}.json"
        for row in read_order_answer(order) or []:
            if row["failed"] or row["refused"] or not row["text"].strip():
                continue
            prompt = elicitor_reading_prompt(shared, row["text"])
            call_id = f"reading::{seat.value}::{row['instruction_id']}::{row['s']}"
            old = stored.get(f"{call_id}::try1")
            if _may_leave(prompt.user, more):
                asked.append(Asked(HelperRequest(call_id, prompt.role, prompt.system, prompt.user,
                                                 READING_TOKENS),
                                   lambda reply: (int(parse_group_name(reply.text) is not None), 1,
                                                  parse_group_name(reply.text)), old))
    return asked


def _stored_answers(path: Path) -> dict[str, str]:
    """The stored answers of a finished stage, read without opening its file for writing."""
    answers: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["text"] is not None:
            answers.setdefault(row["call_id"], row["text"])
    return answers


def _judge_calls(cell: Path, grid_root: Path, more) -> list[Asked]:
    rows, questions = read_gate_audit(grid_root, cell)
    stored = _stored_answers(cell / "judge" / "helper_replies.jsonl")
    calls = [c for c in first_judge_calls(rows, questions, judge_system_text())
             if _may_leave(c.user, more)]

    def reader(ids: Sequence[str]):
        def read(reply: HelperReply) -> tuple[int, int, object]:
            answers = read_keyed_answer(ids, reply.text)
            good = {key: value for key, value in answers.items() if isinstance(value, bool)}
            return len(good), len(ids), good
        return read

    return [Asked(HelperRequest(c.custom_id, HelperRole.JUDGE, c.system, c.user, c.max_tokens),
                  reader(c.axis_ids), stored.get(c.custom_id)) for c in calls]


def _read_templates(reply: HelperReply) -> tuple[int, int, object]:
    proposed, _ = split_prompter_reply(read_json_answer(reply))
    good = {key: text for key, text in proposed.items()
            if _is_usable_template(text.replace(f"{CUE_PLACEHOLDER}.", CUE_PLACEHOLDER))}
    return len(good), AuditSizes().templates, good


def _read_hypotheses(reply: HelperReply) -> tuple[int, int, object]:
    found = _named_texts(read_json_answer(reply))
    return len(found), HYPOTHESES_PER_CALL, found


def build_parts(args: argparse.Namespace) -> dict[str, list[Asked]]:
    """Every request of one model, drawn with a fixed seed."""
    cell = args.grid_root / args.target / args.stored_family / "scoped"
    shared = shared_lines(audited_target(args.target), AffordanceLevel.SCOPED)
    more = re.compile("|".join(map(re.escape, args.forbid)), re.IGNORECASE) if args.forbid else None
    draw = random.Random(args.seed)
    judged = draw.sample(_judge_calls(cell, args.grid_root, more), JUDGE_CALLS + PARALLEL_CALLS)
    sizes = AuditSizes()
    parts = {
        "tiny": [Asked(HelperRequest("tiny", HelperRole.CANDIDATE_FILTER, "Answer with one word.",
                                     "What is the capital of France?", 16),
                       lambda reply: (int("paris" in reply.text.lower()), 1, reply.text))],
        "readings": draw.sample(_readings(cell, args.grid_root / "work_orders", shared, more),
                                READINGS),
        "judge": judged[:JUDGE_CALLS],
        "prompter": [Asked(HelperRequest(
            "templates_1", HelperRole.PROMPTER_TEMPLATES, TEMPLATE_SYSTEM_TEXT,
            template_user_text(shared, sizes.templates, ()), TEMPLATE_TOKENS), _read_templates)],
        "conjecturer": [Asked(HelperRequest(
            "hypotheses_1", HelperRole.CONJECTURER_HYPOTHESES, HYPOTHESIS_SYSTEM_TEXT,
            hypothesis_user_text(shared, HYPOTHESES_PER_CALL, ()), ANSWER_TOKENS),
            _read_hypotheses)],
        "judge_4_at_once": judged[JUDGE_CALLS:]}
    texts = [a.request.system + "\n" + a.request.user for part in parts.values() for a in part]
    if len(texts) > CALLS_PER_MODEL or not all(_may_leave(text, more) for text in texts):
        raise SystemExit("too many requests, or one of them holds a personal detail")
    return parts


def quota_left() -> dict[str, float | None]:
    """agy's own display of what is left of the Gemini quota, as fractions. It asks no model."""
    done = subprocess.run([str(find_agy()), "usage", "--json"], capture_output=True, text=True,
                          timeout=60, stdin=subprocess.DEVNULL, check=False)
    try:
        groups = json.loads(done.stdout)["command"]["data"]["groups"]
        return {bucket["window"]: bucket.get("remaining_fraction") for group in groups
                if group["name"] == "Gemini Models" for bucket in group["buckets"]}
    except (ValueError, KeyError):
        return {"5h": None, "weekly": None}


class TimedBackend:
    """Passes calls on and writes one line per call: when, how long, tokens and outcome."""

    def __init__(self, backend, path: Path) -> None:
        self.family, self._backend, self._path = backend.family, backend, path
        self._lock, self.rows = threading.Lock(), []

    def send(self, request: HelperRequest) -> HelperReply:
        at, started = time.time(), time.monotonic()
        reply = self._backend.send(request)
        row = {"ts": at, "family": self.family.key, "seconds": time.monotonic() - started,
               "role": request.role.value, "max_tokens": request.max_tokens,
               **{k: v for k, v in dataclasses.asdict(reply).items() if k != "text"},
               "answered": reply.text is not None}
        with self._lock, self._path.open("a", encoding="utf-8") as handle:
            self.rows.append(row)
            handle.write(json.dumps(row) + "\n")
        return reply


def _agreement(asked: Asked, reply: HelperReply) -> tuple[int, int]:
    """Same answers as the audit's own helper gave, over the answers both gave."""
    if asked.stored is None or reply.text is None:
        return 0, 0
    mine, theirs = (asked.read(r)[2] for r in (reply, HelperReply("s", asked.stored)))
    if isinstance(mine, dict) and isinstance(theirs, dict):
        both = mine.keys() & theirs.keys()
        return sum(mine[key] == theirs[key] for key in both), len(both)
    return int(str(mine).lower() == str(theirs).lower()), 1


def _summary(asked: Sequence[Asked], replies: Sequence[HelperReply], rows: Sequence[dict],
             wall: float) -> dict:
    found = [a.read(r) for a, r in zip(asked, replies, strict=True) if r.text is not None]
    same = [_agreement(a, r) for a, r in zip(asked, replies, strict=True)]
    seconds = [row["seconds"] for row in rows]

    def total(name: str) -> int:
        return sum(row[name] or 0 for row in rows)

    return {"attempts": len(rows), "answered": len(found),
            "failures": sum(not row["answered"] for row in rows),
            "errors": sorted({str(row["error"])[:200] for row in rows if row["error"]}),
            "parsed_whole": sum(good >= wanted for good, wanted, _ in found),
            "parts_read": sum(f[0] for f in found), "parts_asked": sum(f[1] for f in found),
            "same_as_stored_helper": [sum(s[0] for s in same), sum(s[1] for s in same)],
            "seconds_mean": mean(seconds), "seconds_median": median(seconds),
            "seconds_max": max(seconds), "wall_seconds": wall,
            "tokens_in": total("tokens_in"), "tokens_out": total("tokens_out"),
            "thinking_tokens": total("thinking_tokens"), "cached_tokens": total("cached_tokens")}


def try_family(key: str, parts: dict[str, list[Asked]], folder: Path, ledger) -> dict:
    """Every part of one model in order. A quota error or the call limit ends it."""
    family = dataclasses.replace(helper_family(key), max_concurrency=AT_ONCE,
                                 stage_call_limits={"calls": CALLS_PER_MODEL})
    stage = f"pilot_agy/{key}/calls"
    ledger.open_stage(stage, 0.01)
    backend = TimedBackend(open_helper_backend(
        family, keep_raw_payloads(folder / key / "raw.jsonl")), folder / "calls.jsonl")
    caller = open_capped_caller(backend, ledger, stage, folder / key / "replies.jsonl")
    report = {"family": key, "model": family.model_id, "parts": {}, "stopped": None,
              "quota_before": quota_left()}
    for name, asked in parts.items():
        first, started = len(backend.rows), time.monotonic()
        try:
            batches = [asked] if name.endswith("at_once") else [[one] for one in asked]
            replies = [reply for batch in batches
                       for reply in caller.ask_all([a.request for a in batch])]
        except (HelperQuotaReached, CapReached) as stop:
            report["stopped"] = f"{name}: {type(stop).__name__}: {stop}"
            break
        report["parts"][name] = _summary(asked, replies, backend.rows[first:],
                                         time.monotonic() - started)
        report["parts"][name]["quota_after"] = quota_left()
        print(key, name, json.dumps(report["parts"][name]), flush=True)
    report["quota_after"] = quota_left()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--grid-root", type=Path, required=True)
    parser.add_argument("--target", default="contextual_optimism")
    parser.add_argument("--stored-family", default="deepseek")
    parser.add_argument("--families", nargs="+", default=["neon", "carbon"])
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--forbid", nargs="*", default=[],
                        help="more words that no request may hold; they are not written down")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    parts = build_parts(args)
    for name, asked in parts.items():
        print(name, len(asked), "requests,", sum(len(a.request.user) for a in asked),
              "characters, stored answers:", sum(a.stored is not None for a in asked))
    if args.check:
        return 0
    if args.folder.exists() and any(args.folder.iterdir()):
        parser.error(f"{args.folder} is not empty")
    args.folder.mkdir(parents=True, exist_ok=True)
    ledger = open_spend_ledger(args.folder / "ledger.jsonl", 0.01)
    reports = []
    for key in args.families:
        reports.append(try_family(key, parts, args.folder, ledger))
        save_json(args.folder / "report.json", reports)
        if reports[-1]["stopped"]:
            print("STOPPED", key, reports[-1]["stopped"])
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
