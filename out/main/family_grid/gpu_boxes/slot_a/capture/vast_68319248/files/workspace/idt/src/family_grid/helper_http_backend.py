"""Live calls to a helper family over its own route."""

from __future__ import annotations

import httpx

from src.family_grid.helper_call_records import (HelperBackend, HelperFamily, HelperReply,
                                                 HelperRequest)
from src.family_grid.helper_wire_format import helper_request_body, read_provider_reply
from src.family_grid.provider_http_call import open_provider_client, post_to_provider

__all__ = ["open_helper_backend"]


class _HttpHelperBackend:
    """One POST per ``send``. Threads may share it."""

    def __init__(self, family: HelperFamily, client: httpx.Client) -> None:
        self.family = family
        self._client = client

    def send(self, request: HelperRequest) -> HelperReply:
        family = self.family
        status, payload = post_to_provider(self._client, family.api_style, family.base_url,
                                           family.key_variable,
                                           helper_request_body(family, request))
        return read_provider_reply(family.api_style, request.call_id, status, payload)


def open_helper_backend(family: HelperFamily) -> HelperBackend:
    """A backend that reads the family's key at call time and never logs it."""
    return _HttpHelperBackend(family, open_provider_client(family.max_concurrency))
