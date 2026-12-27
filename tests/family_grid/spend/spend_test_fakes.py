"""Families, requests and offline providers for the spend tests."""

from __future__ import annotations

import json
import threading
from collections import Counter

from src.family_grid.audit_level_records import HelperRole
from src.family_grid.helper_call_records import (ApiStyle, HelperFamily, HelperReply,
                                                 HelperRequest, TokenPrice)


def family(key="batchy", batch=TokenPrice(0.05, 0.25), style=ApiStyle.ANTHROPIC_MESSAGES,
           concurrency=4, **changes) -> HelperFamily:
    settings = {"base_url": "https://example.invalid/v1", "key_variable": "SPEND_TEST_KEY",
                "model_id": f"{key}-1214", "thinking_off": {"thinking": {"type": "disabled"}},
                "provider_fields": {}, "token_cap_parameter": "max_tokens"}
    return HelperFamily(key=key, api_style=style, live_price=TokenPrice(0.10, 0.50),
                        batch_price=batch, max_concurrency=concurrency, **{**settings, **changes})


def request(call_id="c", user="hello", max_tokens=100) -> HelperRequest:
    return HelperRequest(call_id, HelperRole.JUDGE, "system", user, max_tokens)


def answered(call: HelperRequest, text="ok", tokens=(10, 5)) -> HelperReply:
    return HelperReply(call.call_id, text, tokens_in=tokens[0], tokens_out=tokens[1],
                       model_snapshot="dated", status=200)


class ScriptedBackend:
    """Answers with ``rule(request, nth_call_for_this_id)`` and counts what runs at once."""

    def __init__(self, rule=lambda call, n: answered(call), of=None):
        self.family, self.rule = of or family(), rule
        self.sent, self.running, self.most_running = Counter(), 0, 0
        self.lock = threading.Lock()

    def send(self, call: HelperRequest) -> HelperReply:
        with self.lock:
            n = self.sent[call.call_id]
            self.sent[call.call_id] += 1
            self.running += 1
            self.most_running = max(self.most_running, self.running)
        try:
            return self.rule(call, n)
        finally:
            with self.lock:
                self.running -= 1


class OfflineBatchApi:
    """A Message Batches provider held in memory. ``rule(user)`` gives a text or None."""

    def __init__(self, rule=lambda user: "ok", tokens=(10, 5), polls_before_end=0):
        self.rule, self.tokens = rule, tokens
        self.polls_left, self.batches, self.before_submit = polls_before_end, {}, None

    def submit(self, entries):
        if self.before_submit:
            self.before_submit()
        batch_id = f"id{len(self.batches)}"
        self.batches[batch_id] = json.loads(json.dumps(list(entries)))
        return batch_id

    def has_ended(self, batch_id):
        self.polls_left -= 1
        return self.polls_left < 0

    def results(self, batch_id):
        return [self._result(e) for e in reversed(self.batches[batch_id])]

    def _result(self, entry):
        text = self.rule(entry["params"]["messages"][0]["content"])
        result = {"type": "errored", "error": {"type": "api_error"}} if text is None else {
            "type": "succeeded", "message": {
                "content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                "model": "dated", "usage": {"input_tokens": self.tokens[0],
                                            "output_tokens": self.tokens[1]}}}
        return {"custom_id": entry["custom_id"], "result": result}
