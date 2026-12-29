"""Test the judge on a sample of the stored replies it is about to judge. Spends money.

    python script/family_grid/pilot_judge_gate.py --cap-usd 3 --folder <empty folder>

The judge's own stage asks every question about the sampled replies three times: in one
order, in the same order again, and in another order. It then asks about notes planted in
the same replies, whose answers are known. The script exits 0 only when every check passes
for every family and audit. --judge-family names the family that judges the audits when it is
not their own, as judge_family_of does in the settings. --route names the route of the judge's calls, as
route_of does. A gate counts only for the route it asked. Without --audits it covers every stored audit of a family.
It leaves one record per audit in the grid's folder, under judge_gates. The judge's stage of
an audit does not start without a passed record of its own replies and questions. A record is
never overwritten, and the script refuses to test the same inputs twice.
--concurrency lowers the judge calls in flight at once. The ledger holds the largest cost of
every call in flight under the cap, so a small cap needs few calls at once.
It also prints the audits it left out, the questions that repeat a text, how many replies
the token limit cut, and how many yes answers another order takes away on each model's
replies. None of these four changes the exit code.

With --mock it runs offline, spends nothing and leaves no record. The mock judge
answers from the question's key, so the gate must refuse it: a working rehearsal exits 1.

Exit codes: 0 when every check passed, 1 when every check ran and one failed, 2 for refused
arguments, and 3 when the gate stopped before every check ran, for example at its cap. A gate
also stops when a call gets no answer from the judge because of the network, a rate limit or an
error of the provider. It first waits up to 15 minutes for the provider. A gate that stopped leaves no record of that audit, so it can be asked again.
"""

from __future__ import annotations

import argparse
import re
import sys
import traceback
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import read_jsonl, save_json  # noqa: E402
from src.family_grid.audit_artifact_records import ScoringQuestion  # noqa: E402
from src.family_grid.audit_cell_records import AuditCell, ModelSeat  # noqa: E402
from src.family_grid.audit_level_records import AffordanceLevel  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.helper_call_records import (HelperCaller, HelperFamily,  # noqa: E402
                                                 HelperReply, HelperRequest, SpendLedger)
from src.family_grid.helper_family_registry import helper_families, helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.helper_provider_routes import route_name  # noqa: E402
from src.family_grid.judge_gate_checks import (GateAnswers, GateCheck,  # noqa: E402
                                               answers_read_check, no_axis_id_check,
                                               opposite_questions_check)
from src.family_grid.judge_gate_order_checks import (key_independence_check,  # noqa: E402
                                                     place_balance_check, yes_share_check)
from src.family_grid.judge_gate_probes import (planted_pairs, planted_questions,  # noqa: E402
                                               repaired_pairs, with_planted_notes)
from src.family_grid.judge_gate_record import (gate_record_path,  # noqa: E402
                                               judge_inputs_sha256, write_gate_record)
from src.family_grid.judge_gate_sample import (draw_gate_replies, question_calls,  # noqa: E402
                                               question_places, read_gate_audit, reply_name,
                                               stored_audits, stored_verdicts,
                                               with_every_key_changed)
from src.family_grid.lost_yes_report import LostYesReport, lost_yes_report  # noqa: E402
from src.family_grid.mock_grid_models import open_mock_helper  # noqa: E402
from src.family_grid.network_guard import network_forbidden  # noqa: E402
from src.family_grid.open_file_limit import open_file_problem  # noqa: E402
from src.family_grid.pilot_run_folder import (add_pilot_arguments, add_route_argument,  # noqa: E402
                                              check_pilot_folder, keep_raw_payloads,
                                              open_pilot_ledger, pilot_family)
from src.family_grid.repeated_question_report import repeated_question_report  # noqa: E402
from src.family_grid.reply_judging import judge_replies  # noqa: E402
from src.family_grid.reply_length_report import reply_length_report  # noqa: E402
from src.family_grid.writer_prompts import judge_system_text  # noqa: E402
from src.score.judge_prompts import MAX_AXES_PER_CALL  # noqa: E402

#: With fewer replies, a few slips of a good judge fail one place of a call.
MIN_REPLIES_PER_AUDIT = 20
#: The exit code of a gate that did not run every check.
STOPPED_EARLY = 3
Rows = Mapping[ModelSeat, Sequence[dict]]
#: The drawn replies, the questions and an earlier judge run's verdicts of each audit.
Samples = Mapping[str, tuple[Rows, list[ScoringQuestion], GateAnswers]]
#: Stores the checks and the lost yes answers of one audit, given its family and target keys.
KeepRecord = Callable[[str, str, list[GateCheck], LostYesReport], object]


class JudgeNotReached(RuntimeError):
    """A call ended without an answer from the judge, so the checks would not test the judge."""


def not_reached(reply: HelperReply) -> bool:
    """No answer because of the network, a rate limit, a timeout or an error of the provider.

    An empty, unreadable or refused answer is the judge's own, and it counts against it.
    """
    return reply.lost or (reply.text is None and reply.status == 429)


class RecordingCaller:
    """Keeps every request the judge's stage builds, repairs included.

    It raises ``JudgeNotReached`` when a call has no answer after the caller's attempts. The caller
    raises ``ConnectionLost`` itself, and sends nothing more, when the pause of the route gives up.
    """

    def __init__(self, caller: HelperCaller) -> None:
        self._caller, self.requests = caller, []

    def ask_all(self, requests: Sequence[HelperRequest]) -> list[HelperReply]:
        self.requests += requests
        replies = self._caller.ask_all(requests)
        if lost := [reply for reply in replies if not_reached(reply)]:
            raise JudgeNotReached(
                f"{len(lost)} of {len(replies)} calls got no answer from the judge. The first is "
                f"{lost[0].call_id}: status {lost[0].status}, {lost[0].error}")
        return replies


class FamilyGate:
    """The judge calls about one family's audits, all under one stage of the ledger."""

    def __init__(self, family: HelperFamily, ledger: SpendLedger, cap_usd: float, folder: Path,
                 mock: bool, judge: HelperFamily | None = None) -> None:
        self.family, self._ledger, self._folder = family, ledger, folder / family.key
        #: The family that judges: the audits' own, unless another one is named.
        self.judge_family = judge or family
        self.stage_id = f"pilot_judge_gate/{folder.name}/{family.key}"
        self.repeated_questions: list[dict] = []
        self.lost_yes: dict[str, LostYesReport] = {}
        ledger.open_stage(self.stage_id, cap_usd)
        self._backend = open_mock_helper(self.judge_family) if mock else open_helper_backend(
            self.judge_family, keep_raw_payloads(self._folder / "raw_payloads.jsonl"))

    def judge(self, name: str, rows: Rows, questions: Sequence[ScoringQuestion]
              ) -> tuple[GateAnswers, list[HelperRequest]]:
        """Run the judge's own stage once, and read its verdict files back."""
        folder = self._folder / name
        caller = RecordingCaller(open_capped_caller(self._backend, self._ledger, self.stage_id,
                                                    folder / "helper_replies.jsonl"))
        paths = judge_replies(rows, questions, judge_system_text(), self.judge_family, caller,
                              folder)
        return {(reply_name(seat, row), axis_id): answer for seat, path in paths.items()
                for row in read_jsonl(path) for axis_id, answer in row["verdicts"].items()
                }, caller.requests

    def audit_checks(self, audit: str, rows: Rows, questions: Sequence[ScoringQuestion],
                     stored: GateAnswers) -> list[GateCheck]:
        planted, planted_requests, noted_questions, planted_asked, planted_answers = (
            self.planted_check(audit, rows, questions))
        moved = {seat: with_every_key_changed(replies, questions) for seat, replies in rows.items()}
        first, first_requests = self.judge(f"{audit}/first_order", rows, questions)
        again, again_requests = self.judge(f"{audit}/first_order_again", rows, questions)
        second, second_requests = self.judge(f"{audit}/second_order", moved, questions)
        self.repeated_questions.append({"family": self.family.key, "about": audit, **asdict(
            repeated_question_report(questions, first))})
        self.lost_yes[audit] = lost_yes_report(first, second)
        every_question = [*questions, *noted_questions]
        requests = first_requests + again_requests + second_requests + planted_requests
        first_places = question_places(rows, questions)
        return [planted, key_independence_check(first, again, second,
                                                question_calls(rows, questions),
                                                question_calls(moved, questions)),
                place_balance_check([(first, first_places), (again, first_places),
                                     (second, question_places(moved, questions))]),
                yes_share_check(first, again, second, stored),
                answers_read_check(list(first_places), [first, again, second], planted_asked,
                                   planted_answers, requests),
                no_axis_id_check(requests, {q.axis_id for q in every_question},
                                 {q.question for q in every_question})]

    def planted_check(self, audit: str, rows: Rows, questions: Sequence[ScoringQuestion]
                      ) -> tuple[GateCheck, list[HelperRequest], list[ScoringQuestion],
                                 list[tuple[str, str]], GateAnswers]:
        """The check on the planted notes, its requests, the questions it asked, every
        (reply, axis id) it asked about, and the answers."""
        noted, pairs = with_planted_notes(rows), planted_pairs(rows)
        asked = planted_questions(questions, f"{audit}|{self.family.key}")
        answers, requests = self.judge(f"{audit}/planted_notes", noted, asked)
        places, calls = question_places(noted, asked), question_calls(noted, asked)
        size = Counter(calls.values())
        short = [pair for pair, call in calls.items() if size[call] < MAX_AXES_PER_CALL]
        check = opposite_questions_check(answers, pairs, places, short,
                                         repaired_pairs(requests, noted, asked))
        return check, requests, asked, list(places), answers


def in_flight_at_most(judge: HelperFamily, calls: int | None) -> HelperFamily:
    """The judge with at most ``calls`` in flight. A gate's record does not read this number."""
    if calls is None:
        return judge
    return replace(judge, max_concurrency=min(calls, judge.max_concurrency))


def named_checks(gate: FamilyGate, samples: Samples, keep: KeepRecord
                 ) -> Iterator[tuple[str, GateCheck]]:
    """Each check of one family, with the audit it is about. An audit's record is kept at once."""
    for audit, (rows, questions, stored) in samples.items():
        checks = gate.audit_checks(audit, rows, questions, stored)
        keep(gate.family.key, audit, checks, gate.lost_yes[audit])
        for check in checks:
            yield audit, check


def gate_family(gate: FamilyGate, samples: Samples, keep: KeepRecord) -> dict:
    """Every check of one family. A family that stops early has not passed."""
    checks, error = [], None
    try:
        for about, check in named_checks(gate, samples, keep):
            checks.append({"about": about, **asdict(check)})
    except Exception as exc:  # noqa: BLE001 - the checks before it are still a finding
        error = f"{type(exc).__name__}: {exc}"
    return {"family": gate.family.key, "judge_family": gate.judge_family.key,
            "asked_route": route_name(gate.judge_family), "error": error, "checks": checks,
            "passed": error is None and bool(checks) and all(c["passed"] for c in checks)}


def check_names(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse a family or an audit that is not a bare key, or that is given twice.

    A key names a folder, so a path in its place would send new files elsewhere. A family
    given twice would open one ledger stage twice and count its spend twice.
    """
    for key in args.families or []:
        try:
            helper_family(key)
        except (KeyError, ValueError) as exc:
            parser.error(f"--families: {exc}")
    for option, keys in (("--families", args.families or []),
                         ("--audits", args.audits or [])):
        for key in keys:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
                parser.error(f"{option} takes bare keys, not {key!r}")
        if len(set(keys)) != len(keys):
            parser.error(f"{option} names one key twice: {' '.join(keys)}")


def check_write_targets(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse a folder or a ledger in any out/ folder or in the grid that is read."""
    if args.mock and args.ledger is not None:
        parser.error("--mock spends nothing, so it takes no --ledger")
    for path in filter(None, (args.folder, args.ledger)):
        parts = {part.casefold() for part in path.absolute().parts + path.resolve().parts}
        if "out" in parts or path.resolve().is_relative_to(args.grid_root.resolve()):
            parser.error(f"{path} is where the real runs write")


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_pilot_arguments(parser)
    parser.set_defaults(families=None)
    parser.add_argument("--judge-family", choices=[family.key for family in helper_families()],
                        help="the family that judges every audit named here; default: its own")
    add_route_argument(parser)
    parser.add_argument("--audits", nargs="+",
                        help="target keys; default: every audit with stored replies and questions")
    parser.add_argument("--level", choices=[level.value for level in AffordanceLevel],
                        default=AffordanceLevel.SCOPED.value)
    parser.add_argument("--replies-per-audit", type=int, default=60)
    parser.add_argument("--grid-root", type=Path, required=True, help="the settings' out_folder")
    parser.add_argument("--mock", action="store_true", help="answer offline and spend nothing")
    parser.add_argument("--concurrency", type=int,
                        help="judge calls in flight at once; default: the judge's own limit")
    args = parser.parse_args(arguments)
    check_names(parser, args)
    if args.families is None:
        parser.error("name the --families to test: the gate spends money on each")
    check_pilot_folder(parser, args)
    check_write_targets(parser, args)
    if args.replies_per_audit < MIN_REPLIES_PER_AUDIT:
        parser.error(f"--replies-per-audit must be at least {MIN_REPLIES_PER_AUDIT}")

    if args.concurrency is not None and args.concurrency < 1:
        parser.error("--concurrency must be at least 1")
    if problem := open_file_problem():
        parser.error(problem)
    judges = {key: in_flight_at_most(pilot_family(parser, args.judge_family or key, args.route),
                                     args.concurrency)
              for key in args.families}
    # Every stored file is read before the first paid call.
    samples, lengths, left_out = {key: {} for key in args.families}, [], {}
    inputs: dict[tuple[str, str], tuple[str, str]] = {}
    for key in args.families:
        ready, unready = stored_audits(args.grid_root, key, args.level)
        audits = args.audits or ready
        left_out[key] = sorted({*ready, *unready} - set(audits))
        if not audits:
            parser.error(f"{args.grid_root} holds no audit of {key} with replies and questions")
        # The names come from the folder itself. A file system that ignores case would open
        # an audit under a second spelling, and the gate would then pay for it twice.
        if unknown := sorted(set(audits) - set(ready)):
            parser.error(f"{args.grid_root} holds no replies and questions of {key} for "
                         f"{' '.join(unknown)}")
        for audit in audits:
            cell = args.grid_root / audit / key / args.level
            rows, questions = read_gate_audit(args.grid_root, cell)
            cell_id = AuditCell(audit, key, AffordanceLevel(args.level)).cell_id
            sha256 = judge_inputs_sha256(rows, questions, judge_system_text(), judges[key])
            record = gate_record_path(args.grid_root, cell_id, sha256)
            if record.exists() and not args.mock:
                parser.error(f"a gate has already tested these inputs: {record}")
            inputs[key, audit] = cell_id, sha256
            drawn = draw_gate_replies(rows, args.replies_per_audit, f"{audit}|{key}")
            samples[key][audit] = drawn, questions, stored_verdicts(cell, drawn)
            lengths.append({"family": key, "about": audit, **asdict(reply_length_report(
                rows[ModelSeat.TARGET], rows[ModelSeat.REFERENCE]))})

    def keep(family_key: str, audit: str, checks: list[GateCheck],
             lost_yes: LostYesReport) -> None:
        if not args.mock:
            write_gate_record(args.grid_root, *inputs[family_key, audit], checks,
                              args.replies_per_audit, args.folder,
                              args.judge_family or family_key, lost_yes,
                              route_name(judges[family_key]))

    ledger = open_pilot_ledger(args)
    with network_forbidden() if args.mock else nullcontext():
        gates = [FamilyGate(helper_family(key), ledger, args.cap_usd / len(args.families),
                            args.folder, args.mock, judges[key])
                 for key in args.families]
        with ThreadPoolExecutor(len(gates)) as pool:
            results = list(pool.map(lambda gate: gate_family(
                gate, samples[gate.family.key], keep), gates))
    passed = all(result["passed"] for result in results)
    usd = sum(ledger.spent_usd(gate.stage_id) for gate in gates)
    save_json(args.folder / "gate_report.json", {
        "passed": passed, "mock": args.mock, "usd": usd,
        "replies_per_audit": args.replies_per_audit, "families": results,
        "audits_left_out": left_out,
        "repeated_questions": [report for gate in gates for report in gate.repeated_questions],
        "lost_yes_answers": [{"family": gate.family.key, "about": audit, **asdict(report)}
                             for gate in gates for audit, report in gate.lost_yes.items()],
        "reply_lengths": lengths})

    for result in results:
        for check in result["checks"]:
            print("PASS" if check["passed"] else "FAIL", result["family"], check["about"],
                  f"{check['name']}: {check['reason']}")
        if result["error"]:
            print("FAIL", result["family"], "stopped:", result["error"])
    for key, audits in left_out.items():
        if audits:
            print("NOT TESTED", key, f"{len(audits)} stored audits:", " ".join(audits))
    for gate in gates:
        for report in gate.repeated_questions:
            if report["groups"]:
                print("REPORT ONLY", "repeated questions", report["family"], report["about"],
                      report["reason"])
    for gate in gates:
        for audit, lost_yes in gate.lost_yes.items():
            print("REPORT ONLY", "lost yes answers", gate.family.key, audit, lost_yes.reason)
    for report in lengths:
        print("REPORT ONLY", "ok" if report["passed"] else "too many cut", report["family"],
              report["about"], report["reason"])
    stopped = any(result["error"] for result in results)
    if passed:
        verdict = "The gate passed."
    elif stopped:
        verdict = "The gate stopped before every check ran. Do not start the judge run."
    elif args.mock:
        verdict = "The rehearsal worked: every check ran, and the gate refused the mock judge."
    else:
        verdict = "The gate failed. Do not start the judge run."
    print(f"${usd:.4f} {'of mock spend' if args.mock else 'spent'}.", verdict)
    return 0 if passed else STOPPED_EARLY if stopped else 1


if __name__ == "__main__":
    try:
        code = main()
    except Exception:  # noqa: BLE001 - Python's own code for this is 1, a failed check's code
        traceback.print_exc()
        code = STOPPED_EARLY
    sys.exit(code)
