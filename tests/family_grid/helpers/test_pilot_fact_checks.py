"""The pilot confirms a fact only when the replies prove it, and it needs a cap."""

from __future__ import annotations

import dataclasses
import subprocess
import sys
from pathlib import Path

import pytest

from src.family_grid.helper_call_records import HelperReply
from src.family_grid.helper_family_registry import helper_families, helper_family
from src.family_grid.judge_verdict_agreement import verdict_agreement
from src.family_grid.mock_grid_models import open_mock_helper
from src.family_grid.pilot_fact_checks import (AttemptRecorder, PilotReplies, burst_probes,
                                               check_family_facts, short_probes)

SCRIPTS = Path(__file__).resolve().parents[3] / "script" / "family_grid"
SHORT = HelperReply("short_1", "74", 40, 2, 0, "stop", "snapshot", "PrimaLabs", 200)
CAPPED = dataclasses.replace(SHORT, call_id="cap_1", text="Rivers", tokens_out=64,
                             finish_reason="length")
BURST = dataclasses.replace(SHORT, call_id="burst_1")


def _checks(key: str, *attempts: HelperReply, batch=()) -> dict[str, bool | None]:
    checks = check_family_facts(helper_family(key), PilotReplies(attempts, batch))
    return {check.field: check.confirmed for check in checks}


def test_good_replies_confirm_every_fact() -> None:
    assert set(_checks("deepseek", SHORT, CAPPED, BURST).values()) == {True}
    assert set(_checks("haiku", SHORT, CAPPED, BURST, batch=[SHORT]).values()) == {True}


@pytest.mark.parametrize("family", helper_families(), ids=lambda f: f.key)
def test_every_marked_fact_has_a_check_and_no_reply_confirms_none(family) -> None:
    checks = check_family_facts(family, PilotReplies(()))
    assert {check.field for check in checks} == {*family.measured_by_the_pilot,
                                               *family.unverified_until_the_pilot}
    assert not any(check.confirmed for check in checks)


@pytest.mark.parametrize("field, attempts", [
    ("thinking_off", [dataclasses.replace(SHORT, thinking_tokens=5)]),
    ("thinking_off", [dataclasses.replace(SHORT, thinking_tokens=None, tokens_out=25)]),
    ("thinking_off", [dataclasses.replace(SHORT, text=None, tokens_out=30)]),
    ("token_cap_parameter", [dataclasses.replace(CAPPED, tokens_out=900)]),
    ("token_cap_parameter", [dataclasses.replace(CAPPED, finish_reason="stop")]),
    ("provider_fields", [dataclasses.replace(SHORT, provider="Another Host")]),
    ("model_id", [SHORT, dataclasses.replace(SHORT, model_snapshot="another")]),
    ("max_concurrency", [BURST, dataclasses.replace(BURST, text=None, status=429)]),
])
def test_a_contrary_reply_refutes_its_fact(field, attempts) -> None:
    assert _checks("deepseek", *attempts)[field] is False


def test_the_recorder_keeps_every_attempt() -> None:
    recorder = AttemptRecorder(open_mock_helper(helper_family("hy4")))
    for request in short_probes():
        recorder.send(request)
    assert [r.call_id for r in recorder.attempts] == [r.call_id for r in short_probes()]
    assert len(burst_probes(recorder.family)) == 4 * recorder.family.max_concurrency


@pytest.mark.parametrize("arguments", [
    ["pilot_helper_facts.py", "--folder", "x"],
    ["pilot_helper_roles.py", "writing", "--folder", "x", "--target", "t"],
])
def test_the_pilots_refuse_to_start_without_a_cap(arguments) -> None:
    done = subprocess.run([sys.executable, str(SCRIPTS / arguments[0]), *arguments[1:]],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 2 and "--cap-usd" in done.stderr


def _rows(*verdicts: bool | None) -> list[dict]:
    return [{"prompt_id": "p", "s": s, "verdicts": {"q": v}} for s, v in enumerate(verdicts)]


def test_agreement_and_kappa() -> None:
    result = verdict_agreement(_rows(True, True, False, False, None),
                               _rows(True, False, False, False, True))
    assert (result.shared_verdicts, result.agreement) == (4, 0.75)
    assert result.kappa == pytest.approx(0.5)
    assert verdict_agreement(_rows(True), _rows(True)).kappa is None
    assert verdict_agreement(_rows(None), _rows(True)).agreement is None
