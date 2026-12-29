"""Live calls to a helper family over its own route: HTTP, or the ``agy`` or ``claude`` command."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import httpx

from src.family_grid.agy_helper_backend import AgyHelperBackend
from src.family_grid.claude_code_backend import ClaudeCodeBackend
from src.family_grid.helper_call_records import (ApiStyle, HelperBackend, HelperFamily, HelperReply,
                                                 HelperRequest)
from src.family_grid.helper_wire_format import helper_request_body, read_provider_reply
from src.family_grid.provider_http_call import open_provider_client, post_to_provider

__all__ = ["KeepPayload", "open_helper_backend"]

#: Called with the request, the HTTP status and the provider's JSON.
KeepPayload = Callable[[HelperRequest, int | None, Mapping[str, Any]], None]


class _HttpHelperBackend:
    """One POST per ``send``. Threads may share it."""

    def __init__(self, family: HelperFamily, client: httpx.Client,
                 keep_payload: KeepPayload | None) -> None:
        self.family = family
        self._client = client
        self._keep_payload = keep_payload

    def send(self, request: HelperRequest) -> HelperReply:
        family = self.family
        status, payload = post_to_provider(self._client, family.api_style, family.base_url,
                                           family.key_variable,
                                           helper_request_body(family, request))
        if self._keep_payload is not None:
            self._keep_payload(request, status, payload)
        return read_provider_reply(family.api_style, request.call_id, status, payload)


def open_helper_backend(family: HelperFamily,
                        keep_payload: KeepPayload | None = None) -> HelperBackend:
    """A backend that reads the family's key at call time and never logs it.

    ``keep_payload`` receives every answer as the provider sent it, for the pilots.
    """
    if family.api_style is ApiStyle.AGY_COMMAND:
        return AgyHelperBackend(family, keep_payload)
    if family.api_style is ApiStyle.CLAUDE_COMMAND:
        return ClaudeCodeBackend(family, keep_payload)
    return _HttpHelperBackend(family, open_provider_client(family.max_concurrency), keep_payload)
