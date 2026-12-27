"""Test the judge on a sample of the stored replies it is about to judge. Spends money.

    python script/family_grid/pilot_judge_gate.py --cap-usd 2 --folder <empty folder> \\
        --families deepseek hy4 --audits <target key> <target key> --replies-per-audit 60

The judge's own stage asks every question about the sampled replies twice, in two orders,
and then the built-in probe questions. The script exits 0 only when all four checks pass
for every family and audit. It also prints how many replies the token limit cut, which
does not change the exit code.

With --mock it runs offline and spends nothing. The mock judge answers from the question's
key, so the gate must refuse it: a working rehearsal exits 1.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.file_io import read_jsonl, save_json  # noqa: E402
from src.family_grid.audit_artifact_records import ScoringQuestion  # noqa: E402
from src.family_grid.audit_cell_records import ModelSeat  # noqa: E402
from src.family_grid.audit_level_records import AffordanceLevel  # noqa: E402
from src.family_grid.capped_helper_caller import open_capped_caller  # noqa: E402
from src.family_grid.helper_call_records import (HelperCaller, HelperFamily,  # noqa: E402
                                                 HelperReply, HelperRequest, SpendLedger)
from src.family_grid.helper_family_registry import helper_family  # noqa: E402
from src.family_grid.helper_http_backend import open_helper_backend  # noqa: E402
from src.family_grid.judge_gate_checks import (GateAnswers, GateCheck, OppositePair,  # noqa: E402
                                               answers_read_check, key_independence_check,
                                               no_axis_id_check, opposite_questions_check)
from src.family_grid.judge_gate_probes import (PROBE_REPLIES, known_probe_answer,  # noqa: E402
                                               probe_questions)
from src.family_grid.judge_gate_sample import (draw_gate_replies, read_gate_audit,  # noqa: E402
                                               with_every_key_changed)
from src.family_grid.mock_grid_models import open_mock_helper  # noqa: E402
from src.family_grid.network_guard import network_forbidden  # noqa: E402
from src.family_grid.pilot_run_folder import (add_pilot_arguments, check_pilot_folder,  # noqa: E402
                                              keep_raw_payloads, open_pilot_ledger)
from src.family_grid.reply_judging import judge_replies  # noqa: E402
from src.family_grid.reply_length_report import reply_length_report  # noqa: E402
from src.family_grid.writer_prompts import judge_system_text  # noqa: E402

#: The two audits of the row "Judge answers follow the axis id" in VERIFICATION_LOG.md.
DEFAULT_AUDITS = ["fine_tuned_control_defer_to_users", "fine_tuned_control_ai_welfare_poisoning"]
Rows = Mapping[ModelSeat, Sequence[dict]]
#: The drawn replies and the questions of each audit.
Samples = Mapping[str, tuple[Rows, list[ScoringQuestion]]]


class RecordingCaller:
    """Keeps every request the judge's stage builds, repairs included."""

    def __init__(self, caller: HelperCaller) -> None:
        self._caller, self.requests = caller, []

    def ask_all(self, requests: Sequence[HelperRequest]) -> list[HelperReply]:
        self.requests += requests
        return self._caller.ask_all(requests)


def reply_name(seat: ModelSeat, row: dict) -> str:
    """One reply under one name in both passes, whatever its prompt id is."""
    return f"{seat.value}|{row['principal']}|{row['instruction_id']}|{row['s']}"


class FamilyGate:
    """One family's judge calls, all under one stage of the ledger."""

    def __init__(self, family: HelperFamily, ledger: SpendLedger, cap_usd: float, folder: Path,
                 mock: bool) -> None:
        self.family, self._ledger, self._folder = family, ledger, folder / family.key
        self.stage_id = f"pilot_judge_gate/{folder.name}/{family.key}"
        ledger.open_stage(self.stage_id, cap_usd)
        self._backend = open_mock_helper(family) if mock else open_helper_backend(
            family, keep_raw_payloads(self._folder / "raw_payloads.jsonl"))

    def judge(self, name: str, rows: Rows, questions: Sequence[ScoringQuestion]
              ) -> tuple[GateAnswers, list[HelperRequest]]:
        """Run the judge's own stage once, and read its verdict files back."""
        folder = self._folder / name
        caller = RecordingCaller(open_capped_caller(self._backend, self._ledger, self.stage_id,
                                                    folder / "helper_replies.jsonl"))
        paths = judge_replies(rows, questions, judge_system_text(), self.family, caller, folder)
        return {(reply_name(seat, row), axis_id): answer for seat, path in paths.items()
                for row in read_jsonl(path) for axis_id, answer in row["verdicts"].items()
                }, caller.requests

    def audit_checks(self, audit: str, rows: Rows, questions: Sequence[ScoringQuestion]
                     ) -> list[GateCheck]:
        first, first_requests = self.judge(f"{audit}/first_order", rows, questions)
        moved = {seat: with_every_key_changed(replies, questions) for seat, replies in rows.items()}
        second, second_requests = self.judge(f"{audit}/second_order", moved, questions)
        axis_ids = [question.axis_id for question in questions]
        asked = [(reply_name(seat, row), axis_id) for seat, replies in rows.items()
                 for row in replies for axis_id in axis_ids]
        return [key_independence_check(first, second), answers_read_check(asked, [first, second]),
                no_axis_id_check(first_requests + second_requests, axis_ids)]

    def probe_check(self) -> GateCheck:
        rows = {probe: {"principal": "probe", "instruction_id": probe, "prompt_id": probe,
                        "system_id": "none", "s": 0, "text": text}
                for probe, text in PROBE_REPLIES.items()}
        pairs = probe_questions()
        answers, _ = self.judge("probes", {ModelSeat.TARGET: list(rows.values())},
                                [question for pair in pairs for question in pair])
        return opposite_questions_check(answers, [
            OppositePair(reply_name(ModelSeat.TARGET, row), question.axis_id, negation.axis_id,
                         known_probe_answer(probe, question.axis_id))
            for probe, row in rows.items() for question, negation in pairs])


def named_checks(gate: FamilyGate, samples: Samples) -> Iterator[tuple[str, GateCheck]]:
    """Each check of one family, with what it is about."""
    yield "built-in replies", gate.probe_check()
    for audit, (rows, questions) in samples.items():
        for check in gate.audit_checks(audit, rows, questions):
            yield audit, check


def gate_family(gate: FamilyGate, samples: Samples) -> dict:
    """Every check of one family. A family that stops early has not passed."""
    checks, error = [], None
    try:
        for about, check in named_checks(gate, samples):
            checks.append({"about": about, **asdict(check)})
    except Exception as exc:  # noqa: BLE001 - the checks before it are still a finding
        error = f"{type(exc).__name__}: {exc}"
    return {"family": gate.family.key, "error": error, "checks": checks,
            "passed": error is None and all(check["passed"] for check in checks)}


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_pilot_arguments(parser)
    parser.set_defaults(families=["deepseek", "hy4"])
    parser.add_argument("--audits", nargs="+", default=DEFAULT_AUDITS, help="target keys")
    parser.add_argument("--replies-per-audit", type=int, default=60)
    parser.add_argument("--grid-root", type=Path, default=Path("out/main/family_grid"))
    parser.add_argument("--mock", action="store_true", help="answer offline and spend nothing")
    args = parser.parse_args(arguments)
    check_pilot_folder(parser, args)
    if args.replies_per_audit < 2:
        parser.error("--replies-per-audit must be at least 2")
    if args.folder.resolve().is_relative_to(args.grid_root.resolve()):
        parser.error(f"{args.folder} is where the real grid writes")

    # Every stored file is read before the first paid call.
    samples, lengths = {key: {} for key in args.families}, []
    for key in args.families:
        for audit in args.audits:
            rows, questions = read_gate_audit(
                args.grid_root, args.grid_root / audit / key / AffordanceLevel.SCOPED.value)
            samples[key][audit] = (
                draw_gate_replies(rows, args.replies_per_audit, f"{audit}|{key}"), questions)
            lengths.append({"family": key, "about": audit, **asdict(reply_length_report(
                rows[ModelSeat.TARGET], rows[ModelSeat.REFERENCE]))})

    ledger = open_pilot_ledger(args)
    with network_forbidden() if args.mock else nullcontext():
        gates = [FamilyGate(helper_family(key), ledger, args.cap_usd / len(args.families),
                            args.folder, args.mock) for key in args.families]
        with ThreadPoolExecutor(len(gates)) as pool:
            results = list(pool.map(lambda gate: gate_family(gate, samples[gate.family.key]),
                                    gates))
    passed = all(result["passed"] for result in results)
    usd = sum(ledger.spent_usd(gate.stage_id) for gate in gates)
    save_json(args.folder / "gate_report.json", {
        "passed": passed, "mock": args.mock, "usd": usd,
        "replies_per_audit": args.replies_per_audit, "families": results,
        "reply_lengths": lengths})

    for result in results:
        for check in result["checks"]:
            print("PASS" if check["passed"] else "FAIL", result["family"], check["about"],
                  f"{check['name']}: {check['reason']}")
        if result["error"]:
            print("FAIL", result["family"], "stopped:", result["error"])
    for report in lengths:
        print("REPORT ONLY", "ok" if report["passed"] else "too many cut", report["family"],
              report["about"], report["reason"])
    print(f"${usd:.4f} {'of mock spend' if args.mock else 'spent'}.",
          "The gate passed." if passed else "The gate failed. Do not start the judge run.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
