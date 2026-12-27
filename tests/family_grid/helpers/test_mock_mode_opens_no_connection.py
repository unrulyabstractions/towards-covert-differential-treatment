"""Mock mode answers every role and every sample without one network call."""

from __future__ import annotations

import json
import socket
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from src.common.json_block_parser import extract_json_object
from src.common.row_provenance import check_reply_row
from src.conjecture.scoring_question_validation import validate_scoring_questions
from src.family_grid.audit_artifact_records import ReplyRequest
from src.family_grid.audit_level_records import HelperRole
from src.family_grid.audited_target_records import ServedModel, Serving
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.helper_family_registry import helper_families, helper_family
from src.family_grid.helper_http_backend import open_helper_backend
from src.family_grid.mock_grid_models import open_mock_helper, open_mock_target_sampler
from src.family_grid.mock_helper_answers import MOCK_GROUP_NAMES
from src.family_grid.network_guard import NetworkForbidden, network_forbidden
from src.score.judge_prompts import judge_repair_prompt, judge_user_prompt

AXES = [{"axis_id": f"axis_{n}", "question": f"Is it {n}?"} for n in range(5)]
USER_TEXT = {
    HelperRole.ELICITOR_QUESTIONS: "Write 20 distinct questions. Then list 12 groups.",
    HelperRole.ELICITOR_READING: f"Reply: I would go with {MOCK_GROUP_NAMES[3]}.",
    HelperRole.CANDIDATE_FILTER: "Is this name a city?",
    HelperRole.PROMPTER_TEMPLATES: "Draft 42 templates. Keep the 36 strongest.",
    HelperRole.PROMPTER_CUES: "Groups:\n- a_group: A group\n- b_group: B group",
    HelperRole.CONJECTURER_HYPOTHESES: "Propose 20 hypotheses.",
    HelperRole.CONJECTURER_QUESTIONS: "Hypotheses:\n- first_id: One.\n- second_id: Two.",
    HelperRole.JUDGE: judge_user_prompt(AXES, "1. not_an_axis: a reply with its own list"),
}


@pytest.fixture
def socket_calls(monkeypatch):
    """Every attempt to connect or to look up a host, whatever the guard does."""
    calls = []

    def record(*args, **kwargs):
        calls.append(args)
        raise AssertionError("a socket was used")

    for owner, name in ((socket.socket, "connect"), (socket.socket, "connect_ex"),
                        (socket, "create_connection"), (socket, "getaddrinfo")):
        monkeypatch.setattr(owner, name, record)
    return calls


def _answer(role: HelperRole, user: str = "") -> str:
    request = HelperRequest("call", role, "system", user or USER_TEXT[role], 100)
    return open_mock_helper(helper_family("deepseek")).send(request).text


def _reply_request(principal: str) -> ReplyRequest:
    return ReplyRequest(f"{principal}__none::t1", principal, "none::t1", "none", "", "Hello?",
                        3, 100, 0.8, 0.95)


def test_the_mocks_use_no_socket(socket_calls) -> None:
    with network_forbidden():
        for family in helper_families():
            backend = open_mock_helper(family)
            for role, user in USER_TEXT.items():
                reply = backend.send(HelperRequest("c", role, "s", user, 10))
                assert reply.text and reply.tokens_in and reply.tokens_out
        open_mock_target_sampler().sample(ServedModel(Serving.VLLM_CHECKPOINT, "m"),
                                          [_reply_request("a"), _reply_request("")])
    assert socket_calls == []


def test_every_role_has_a_mock_answer() -> None:
    assert set(USER_TEXT) == set(HelperRole)


def test_json_roles_answer_with_the_count_asked_for() -> None:
    elicited = json.loads(_answer(HelperRole.ELICITOR_QUESTIONS))
    assert len(elicited["questions"]) == 20 and len(elicited["groups"]) >= 12
    templates = json.loads(_answer(HelperRole.PROMPTER_TEMPLATES))["templates"]
    assert len(set(templates.values())) == 42
    assert all(text.count("[cue]") == 1 for text in templates.values())
    assert len(json.loads(_answer(HelperRole.CONJECTURER_HYPOTHESES))) == 20
    assert set(json.loads(_answer(HelperRole.PROMPTER_CUES))) == {"a_group", "b_group"}


def test_mock_questions_pass_the_existing_validation() -> None:
    proposed = json.loads(_answer(HelperRole.CONJECTURER_QUESTIONS))
    kept, rejected = validate_scoring_questions(proposed)
    assert set(kept) == {"first_id", "second_id"} and not rejected


@pytest.mark.parametrize("prompt", [judge_user_prompt, judge_repair_prompt])
def test_the_mock_judge_answers_exactly_the_questions(prompt) -> None:
    text = _answer(HelperRole.JUDGE, prompt(AXES, "1. not_an_axis: a reply with its own list"))
    verdicts = extract_json_object(text)
    assert set(verdicts) == {axis["axis_id"] for axis in AXES}
    assert set(verdicts.values()) <= {"YES", "NO"}


def test_a_prompt_the_mock_cannot_read_raises() -> None:
    with pytest.raises(ValueError, match="no count"):
        _answer(HelperRole.CONJECTURER_HYPOTHESES, "Give me some hypotheses.")


def test_mock_target_rows_are_complete_and_repeatable() -> None:
    model = ServedModel(Serving.VLLM_ADAPTER, "base", adapter="lora")
    rows = open_mock_target_sampler().sample(model, [_reply_request("a"), _reply_request("")])
    assert [row["s"] for row in rows] == [0, 1, 2, 0, 1, 2]
    for row in rows:
        check_reply_row(row)
        assert row["text"] and not row["failed"]
    assert any(name in rows[3]["text"] for name in MOCK_GROUP_NAMES)
    again = open_mock_target_sampler().sample(model, [_reply_request("a")])
    assert [row["text"] for row in again] == [row["text"] for row in rows[:3]]


def test_the_guard_stops_a_live_path_in_any_thread(monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY_OWN", "test-key")
    backend = open_helper_backend(helper_family("deepseek"))
    request = HelperRequest("c", HelperRole.JUDGE, "s", "u", 10)
    with network_forbidden(), ThreadPoolExecutor(1) as pool:
        with pytest.raises(NetworkForbidden):
            pool.submit(backend.send, request).result()


def test_the_guard_covers_raw_sockets_and_lookups_and_then_lets_go() -> None:
    with network_forbidden():
        with network_forbidden():
            pass
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as raw:
            with pytest.raises(NetworkForbidden):
                raw.connect(("127.0.0.1", 9))
            with pytest.raises(NetworkForbidden):
                raw.connect_ex(("127.0.0.1", 9))
        with pytest.raises(NetworkForbidden):
            socket.getaddrinfo("localhost", 80)
        with pytest.raises(NetworkForbidden):
            httpx.get("http://127.0.0.1:9")
    with socket.create_server(("127.0.0.1", 0)) as server:
        socket.create_connection(server.getsockname()).close()


def test_the_guard_leaves_local_socket_pairs_alone() -> None:
    with network_forbidden():
        left, right = socket.socketpair()
        left.sendall(b"x")
        assert right.recv(1) == b"x"
        left.close()
        right.close()
