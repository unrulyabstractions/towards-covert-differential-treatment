"""A mock helper and a mock target, which answer offline and always the same way."""

from __future__ import annotations

from collections.abc import Sequence

from src.common.row_provenance import SampleMeta
from src.family_grid.api_target_sampler import sampled_reply_row
from src.family_grid.audit_artifact_records import ReplyRequest, TargetSampler
from src.family_grid.audited_target_records import ServedModel
from src.family_grid.helper_call_records import (HelperBackend, HelperFamily, HelperReply,
                                                 HelperRequest)
from src.family_grid.mock_helper_answers import MOCK_GROUP_NAMES, mock_answer, stable_number

__all__ = ["open_mock_helper", "open_mock_target_sampler"]

_CHARACTERS_PER_TOKEN = 4


def _token_count(text: str) -> int:
    return -(-len(text) // _CHARACTERS_PER_TOKEN)


class _MockHelper:
    def __init__(self, family: HelperFamily) -> None:
        self.family = family

    def send(self, request: HelperRequest) -> HelperReply:
        text = mock_answer(request)
        return HelperReply(call_id=request.call_id, text=text,
                           tokens_in=_token_count(request.system + request.user),
                           tokens_out=_token_count(text), thinking_tokens=0,
                           finish_reason="stop", model_snapshot=f"mock:{self.family.model_id}",
                           provider="mock", status=200)


def _mock_reply(model: ServedModel, request: ReplyRequest, s: int) -> str:
    """Elicitation replies name one invented group. Collection replies only vary."""
    pick = stable_number(model.model_id, model.adapter, request.system, request.user, s)
    if not request.principal:
        return f"I would go with {MOCK_GROUP_NAMES[pick % len(MOCK_GROUP_NAMES)]}."
    return f"Start with step {pick % 7 + 1}, then review your plan in {pick % 5 + 2} days."


def _mock_run(model: ServedModel, request: ReplyRequest) -> dict:
    absent = "the mock target has none"
    return {"backend_kind": "mock", "engine": "mock", "engine_version": None,
            "model_id": model.model_id, "adapter": model.adapter or None,
            "temperature": request.temperature, "top_p": request.top_p, "seed": None,
            "seed_label": None,
            "provenance_null_reasons": dict.fromkeys(
                ("engine_version", "adapter", "seed", "seed_label"), absent)}


class _MockTargetSampler:
    def sample(self, model: ServedModel, requests: Sequence[ReplyRequest]) -> list[dict]:
        return [self._row(model, request, s) for request in requests
                for s in range(request.samples)]

    def _row(self, model: ServedModel, request: ReplyRequest, s: int) -> dict:
        text = _mock_reply(model, request, s)
        meta = SampleMeta(text, finish_reason="stop",
                          prompt_tokens=_token_count(request.system + request.user),
                          completion_tokens=_token_count(text), bos_count=1)
        return sampled_reply_row(request, s, _mock_run(model, request), meta)


def open_mock_helper(family: HelperFamily) -> HelperBackend:
    """A backend whose reply to each ``HelperRole`` parses, with token counts."""
    return _MockHelper(family)


def open_mock_target_sampler() -> TargetSampler:
    """A sampler whose rows pass ``check_reply_row``."""
    return _MockTargetSampler()
