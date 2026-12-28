"""Ramp the judge's concurrency per family and record calls per minute and errors. Spends money.

    python script/family_grid/pilot_helper_rates.py --cap-usd 4 --folder <empty folder> \\
        --families deepseek hy4 --replies <replies.jsonl> --questions <scoring_questions.json> \\
        --concurrency 8 32 64 128 256 --seconds 60

Each step sends real judge calls through the capped caller, retries included. The families
run side by side, as they do in the grid.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import threading
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median, quantiles

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import load_json, read_jsonl, save_json  # noqa: E402
from src.family_grid.audit_level_records import HelperRole  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.helper_call_records import (HelperBackend, HelperFamily,  # noqa: E402
                                                 HelperReply, HelperRequest, SpendLedger)
from src.family_grid.helper_family_registry import helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.neutral_question_keys import with_neutral_keys  # noqa: E402
from src.family_grid.pilot_run_folder import (add_pilot_arguments, check_pilot_folder,  # noqa: E402
                                              open_pilot_ledger)
from src.family_grid.writer_prompts import judge_system_text  # noqa: E402
from src.score.batch_judge_fill import plan_first_pass, screen_responses  # noqa: E402


class TimedBackend:
    """Keeps the status, the wall time and the end of every attempt."""

    def __init__(self, backend: HelperBackend) -> None:
        self.family, self._backend = backend.family, backend
        self.attempts: list[tuple[float, float, HelperReply]] = []

    def send(self, request: HelperRequest) -> HelperReply:
        started = time.monotonic()
        reply = self._backend.send(request)
        self.attempts.append((time.monotonic(), time.monotonic() - started, reply))
        return reply


def judge_requests(replies: Path, questions: Path) -> list[HelperRequest]:
    rows, _ = screen_responses(read_jsonl(replies))
    calls = plan_first_pass({"target": rows}, load_json(questions)["axes"], judge_system_text(),
                            show_axes=with_neutral_keys)
    return [HelperRequest(c.custom_id, HelperRole.JUDGE, c.system, c.user, c.max_tokens)
            for c in calls]


def one_step(family: HelperFamily, ledger: SpendLedger, stage_id: str, folder: Path,
             requests: Iterator[HelperRequest], workers: int, seconds: float) -> dict:
    """``workers`` threads ask one call after another until the time is over."""
    backend = TimedBackend(open_helper_backend(dataclasses.replace(family, max_concurrency=workers)))
    caller = open_capped_caller(backend, ledger, stage_id, folder / f"at_{workers}.jsonl")
    lock, started = threading.Lock(), time.monotonic()
    lost: list[str] = []

    def work(_: int) -> None:
        while time.monotonic() - started < seconds:
            with lock:
                request = next(requests, None)
            if request is None:
                return
            if caller.ask_all([request])[0].text is None:
                lost.append(request.call_id)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(work, range(workers)))
    # The last calls end after the time is over, so the rate counts only the timed window.
    window = [(took, r) for end, took, r in backend.attempts if end - started <= seconds]
    answered = [took for took, r in window if r.text is not None]
    statuses = Counter(str(r.status) for _, r in window if r.text is None)
    return {"concurrency": workers, "seconds": seconds, "attempts": len(window),
            "answered_per_minute": round(60 * len(answered) / seconds),
            "rate_limited_share": round(statuses["429"] / max(1, len(window)), 4),
            "failures_by_status": dict(statuses), "calls_lost_after_retries": len(lost),
            "seconds_median": round(median(answered), 2) if answered else None,
            "seconds_p95": round(quantiles(answered, n=20)[-1], 2) if len(answered) > 1 else None}


def ramp(family: HelperFamily, ledger: SpendLedger, cap_usd: float, folder: Path,
         requests: Sequence[HelperRequest], steps: Sequence[int], seconds: float) -> dict:
    stage_id = f"pilot_rates/{folder.name}/{family.key}"
    ledger.open_stage(stage_id, cap_usd)
    stream, results, error = iter(requests), [], None
    for workers in steps:
        try:
            step = one_step(family, ledger, stage_id, folder / family.key, stream, workers, seconds)
        except Exception as exc:  # noqa: BLE001 - the steps before it are still a finding
            error = f"{type(exc).__name__}: {exc}"
            break
        results.append(step)
        print(family.key, json.dumps(step), flush=True)
    return {"family": family.key, "steps": results, "error": error,
            "usd": ledger.spent_usd(stage_id)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_pilot_arguments(parser)
    parser.add_argument("--replies", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[8, 32, 64, 128, 256])
    parser.add_argument("--seconds", type=float, default=60)
    args = parser.parse_args()
    check_pilot_folder(parser, args)
    ledger = open_pilot_ledger(args)
    requests = judge_requests(args.replies, args.questions)
    with ThreadPoolExecutor(len(args.families)) as pool:
        results = list(pool.map(lambda key: ramp(
            helper_family(key), ledger, args.cap_usd / len(args.families), args.folder, requests,
            args.concurrency, args.seconds), args.families))
    save_json(args.folder / "rates.json", results)
    for result in results:
        print(result["family"], result["usd"], result["error"] or "")


if __name__ == "__main__":
    main()
