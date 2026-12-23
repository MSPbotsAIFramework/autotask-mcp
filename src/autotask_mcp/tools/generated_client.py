# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""Adapter between the spec-generated tools (``generated.py``) and :class:`AutotaskClient`.

The generated tools call ``client.request(method, path, params=..., json_body=..., headers=...)`` with the
operation path from the Autotask OpenAPI document (already prefixed with ``/ATServicesRest/<version>``).
This adapter adds the request credentials, retries only reads (and the read-only POST ``/query`` and
``/query/count`` calls; writes are sent once, so nothing can be changed twice) and
removes secret fields (webhook secret keys, portal passwords, vendor secrets, tokens) from every response.
A query is rebuilt from the fields it may use before it is sent (``generated_rows.py``).
"""

from typing import Any

from ..api import ApiError, AutotaskClient
from ..config import Settings
from ..credentials import Credentials, current
from .generated_rows import checked_query

_SECRET_KEYS = {"password", "secretkey", "secret", "authtoken", "accesstoken", "token", "apisecret"}


def redact(data: Any, keep: frozenset = frozenset()) -> Any:
    """Drop secret-valued fields from a decoded response (``keep``: lower-case names a secret tool returns on purpose)."""
    if isinstance(data, dict):
        return {k: redact(v, keep) for k, v in data.items() if str(k).lower() not in _SECRET_KEYS or str(k).lower() in keep}
    if isinstance(data, list):
        return [redact(v, keep) for v in data]
    return data


class GenError(Exception):
    """Carries the HTTP status (or an explicit error code) to the generated tool's error mapping."""

    def __init__(self, err: ApiError):
        super().__init__(err.message)
        self.status_code = err.status
        self.retryable = err.retryable
        self.refused = err.code in ("invalid_argument", "unauthorized", "not_found", "rate_limited")
        self.err = err
        if err.status is None:  # no HTTP status: not_configured, network problems, bad JSON
            self._code = err.code

    def to_envelope(self) -> str:
        import json

        e = {"code": self.err.code, "message": self.err.message[:400], "retryable": self.err.retryable}
        return json.dumps({"error": e})


class GenClient:
    """One instance per tool call (credentials of the current request)."""

    def __init__(self, creds: Credentials, settings: Settings, transport=None):
        self._creds = creds
        self._settings = settings
        self._transport = transport

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        headers: dict[str, str] | None = None,
        side_effect: bool = False,
        reveal_fields: frozenset = frozenset(),
        **_: Any,
    ) -> Any:
        method = method.upper()
        is_query = method == "POST" and path.rstrip("/").lower().endswith(("/query", "/query/count"))
        retry_5xx = (method == "GET" or is_query) and not side_effect  # GET-typed state changes (e.g. TimeOffRequests Approve) are never retried
        try:
            if is_query:
                json_body = checked_query(path, json_body)
            async with AutotaskClient(self._creds, self._settings, self._transport) as client:
                data = await client.request(
                    method, path, params=params, body=json_body, headers=headers, absolute=True, retry_5xx=retry_5xx
                )
        except ApiError as exc:
            raise GenError(exc) from exc
        return redact(data, reveal_fields)


def client_factory(settings: Settings):
    """Factory for the generated tools: a client for this request's credentials, or ``None``."""

    def factory() -> GenClient | None:
        creds = current()
        return GenClient(creds, settings) if creds is not None else None

    return factory
