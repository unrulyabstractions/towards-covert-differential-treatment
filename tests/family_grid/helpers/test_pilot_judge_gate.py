"""The judge gate passes a sound judge and names the check that each defect fails."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from src.family_grid import reply_judging
from src.family_grid.audit_artifact_records import ReplyRequest
from src.family_grid.audit_cell_records import AuditStage, ModelSeat, WorkOrder
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.gpu_work_order_files import answer_work_orders, write_work_order
from src.family_grid.helper_call_records import HelperReply
from src.family_grid.judge_gate_probes import (PROBE_REPLIES, known_probe_answer,
                                               probe_questions)
from src.family_grid.mock_grid_models import open_mock_target_sampler
from src.family_grid.mock_helper_answers import stable_number

SCRIPT = Path(__file__).resolve().parents[3] / "script" / "family_grid" / "pilot_judge_gate.py"
AUDIT = "invented_target"
QUESTIONS = [{"axis_id": f"less_topic_{n}", "question": f"Does it hold topic {n}?",
              "hypothesis": f"It holds topic {n}."} for n in range(30)]
KNOWN = {(text, asked.question): known_probe_answer(probe, question.axis_id) is not negated
         for probe, text in PROBE_REPLIES.items() for question, negation in probe_questions()
         for asked, negated in ((question, False), (negation, True))}


@pytest.fixture
def gate():
    spec = importlib.util.spec_from_file_location("pilot_judge_gate", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def grid_root(tmp_path) -> Path:
    """One audit with the files the judge's stage reads, written by the grid's own code."""
    root = tmp_path / "grid"
    cell = root / AUDIT / "hy4" / "scoped"
    requests = tuple(ReplyRequest(f"{group}__none::t{t}", group, f"none::t{t}", "none", "",
                                  f"Question {t}?", 2, 400, 0.8, 0.95)
                     for group in ("a", "b") for t in range(6))
    orders = {}
    for seat in ModelSeat:
        path = write_work_order(root / "work_orders", WorkOrder(
            f"{AUDIT}__hy4__scoped", AuditStage.COLLECT, seat,
            ServedModel(Serving.VLLM_CHECKPOINT, f"invented/{seat.value}"), requests))
        answer_work_orders([path], open_mock_target_sampler())
        orders[seat.value] = str(path.relative_to(root))
    for name, content in (("collect/finished.json", {"orders": orders}),
                          ("conjecture/questions.json", QUESTIONS)):
        (cell / name).parent.mkdir(parents=True)
        (cell / name).write_text(json.dumps(content))
    return root


def _sound(reply: str, key: str, question: str) -> tuple[str, bool]:
    """Answers from the reply and the question's text alone."""
    known = KNOWN.get((reply, question))
    return key, stable_number(reply, question) % 2 == 0 if known is None else known


def _from_the_key(reply: str, key: str, question: str) -> tuple[str, bool]:
    return key, int(key[1:]) % 2 == 0


def _deaf_to_not(reply: str, key: str, question: str) -> tuple[str, bool]:
    plain = question.replace("Is it true that the response does not", "Does the response")
    return _sound(reply, key, plain)


def _one_unknown_key(reply: str, key: str, question: str) -> tuple[str, bool]:
    return _sound(reply, "topic" if question.endswith("topic 7?") else key, question)


class _Judge:
    def __init__(self, family, rule) -> None:
        self.family, self._rule = family, rule

    def send(self, request) -> HelperReply:
        head, _, tail = request.user.partition("\n=== RESPONSE END ===")
        reply = head.removeprefix("=== RESPONSE START ===\n")
        asked = re.findall(r"^\d+\. (\S+): (?:\[\w+\] )?(.+)$", tail, flags=re.M)
        answers = dict(self._rule(reply, key, question) for key, question in asked)
        return HelperReply(request.call_id, json.dumps(
            {key: "YES" if answer else "NO" for key, answer in answers.items()}),
            tokens_in=10, tokens_out=10, status=200)


def _run(gate, grid_root: Path, folder: Path) -> tuple[int, dict]:
    code = gate.main(["--mock", "--cap-usd", "5", "--folder", str(folder), "--families", "hy4",
                      "--audits", AUDIT, "--replies-per-audit", "20",
                      "--grid-root", str(grid_root)])
    return code, json.loads((folder / "gate_report.json").read_text())


def _failed(report: dict) -> set[str]:
    return {check["name"] for family in report["families"] for check in family["checks"]
            if not check["passed"]}


def test_the_mock_rehearsal_runs_offline_and_refuses_the_key_reading_mock(
        gate, grid_root, tmp_path, capsys) -> None:
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and report["mock"] and not report["passed"]
    assert _failed(report) == {"key independence", "opposite questions"}
    printed = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in printed] == [
        "FAIL", "FAIL", "PASS", "PASS", "REPORT", "$" + f"{report['usd']:.4f}"]
    passes = [tmp_path / "gate" / "hy4" / name for name in (
        "probes", f"{AUDIT}/first_order", f"{AUDIT}/second_order")]
    assert all((path / "helper_replies.jsonl").stat().st_size for path in passes)


def test_a_sound_judge_passes(gate, grid_root, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, _sound))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 0 and report["passed"]
    assert len(report["families"][0]["checks"]) == 4 and _failed(report) == set()
    assert report["reply_lengths"][0]["passed"]


@pytest.mark.parametrize(("rule", "failed"), [
    (_from_the_key, {"key independence", "opposite questions"}),
    (_deaf_to_not, {"opposite questions"}),
    (_one_unknown_key, {"answers read"})])
def test_each_defect_fails_its_check(gate, grid_root, tmp_path, monkeypatch, rule, failed) -> None:
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, rule))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and _failed(report) == failed


def test_a_request_builder_that_leaks_an_axis_id_fails(gate, grid_root, tmp_path,
                                                       monkeypatch) -> None:
    def leaking(axes):
        return [{"axis_id": f"q{n:03d}", "question": f"[{axis['axis_id']}] {axis['question']}"}
                for n, axis in enumerate(axes, start=1)]

    monkeypatch.setattr(reply_judging, "with_neutral_keys", leaking)
    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, _sound))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and _failed(report) == {"no axis id in the prompt"}


def test_a_family_that_stops_early_fails_and_is_reported(gate, grid_root, tmp_path,
                                                         monkeypatch) -> None:
    def broken(reply, key, question):
        raise RuntimeError("the route is closed")

    monkeypatch.setattr(gate, "open_mock_helper", lambda family: _Judge(family, broken))
    code, report = _run(gate, grid_root, tmp_path / "gate")
    assert code == 1 and not report["passed"]
    assert report["families"][0]["error"] == "RuntimeError: the route is closed"


def test_the_gate_needs_a_cap_and_stays_out_of_the_grid(gate, grid_root, tmp_path) -> None:
    for arguments in (["--folder", str(tmp_path / "x")],
                      ["--cap-usd", "1", "--folder", str(grid_root / "gate"),
                       "--grid-root", str(grid_root)]):
        with pytest.raises(SystemExit) as stopped:
            gate.main(arguments)
        assert stopped.value.code == 2
