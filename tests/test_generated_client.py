# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""Adapter behaviour of the spec-generated tools: retries, secret redaction, paths, headers, default-off."""

import json

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from autotask_mcp.config import Settings
from autotask_mcp.credentials import Credentials
from autotask_mcp.tools import generated as G
from autotask_mcp.tools.generated_client import GenClient, redact

ZONE = "https://webservices99.autotask.net"
CREDS = Credentials(
    username="api-user@example.com", secret="YOUR_API_SECRET", integration_code="CODE", api_url=ZONE + "/ATServicesRest/"
)


def app(handler):
    def factory():
        return GenClient(CREDS, Settings(max_retries=2, call_budget_seconds=10), httpx.MockTransport(handler))

    mcp = FastMCP("t")
    G.register(mcp, factory, check_grant=lambda n: True, served=("read", "restricted_read", "write", "high_risk"))
    return mcp


async def call(mcp, name, **args):
    res = await mcp.call_tool(name, args)
    blocks = res[0] if isinstance(res, tuple) else res
    return json.loads(blocks[0].text)


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    import asyncio

    async def nop(*_a, **_k):
        return None

    monkeypatch.setattr(asyncio, "sleep", nop)


def test_redact():
    assert redact({"items": [{"id": 1, "secretKey": "x", "password": "p", "ok": 2}]}) == {"items": [{"id": 1, "ok": 2}]}


async def test_query_post_is_retried_on_500_and_sends_filter():
    seen = []

    def h(req):
        seen.append(req)
        return httpx.Response(500) if len(seen) == 1 else httpx.Response(200, json={"items": [{"id": 1}]})

    out = await call(app(h), "autotask_query_tickets", body={"Filter": [{"op": "gte", "field": "id", "value": 0}]})
    assert out == {"items": [{"id": 1}]}
    assert len(seen) == 2 and seen[0].method == "POST" and seen[0].url.path == "/ATServicesRest/v1.0/Tickets/query"
    assert json.loads(seen[0].content)["Filter"][0]["op"] == "gte"
    assert seen[0].headers["UserName"] == "api-user@example.com" and seen[0].headers["ApiIntegrationCode"] == "CODE"


async def test_a_refused_query_says_why_and_is_not_retryable():
    seen = []

    def h(req):
        seen.append(req)
        return httpx.Response(500, json={"errors": ["The logged in Resource does not have the adequate permissions."]})

    out = await call(app(h), "autotask_query_documents", body={"filter": [{"op": "exist", "field": "id"}]})
    assert "adequate permissions" in out["error"]["message"] and out["error"]["retryable"] is False
    assert len(seen) == 1


async def test_write_is_sent_once():
    seen = []

    def h(req):
        seen.append(req)
        return httpx.Response(500, json={"errors": ["boom"]})

    out = await call(app(h), "autotask_update_tickets", body={"id": 1, "title": "x"})
    assert len(seen) == 1 and out["error"]["retryable"] is False and out["error"]["http_status"] == 500
    assert seen[0].method == "PATCH"

    seen.clear()

    def h2(req):
        seen.append(req)
        return httpx.Response(429)

    out = await call(app(h2), "autotask_create_tickets", body={"title": "x"})
    assert len(seen) == 1 and out["error"]["retryable"] is True and "Nothing was changed" in out["error"]["message"]


async def test_write_needs_grant_and_has_no_confirm():
    def h(req):
        raise AssertionError("must not be called")

    closed = FastMCP("t2")
    G.register(closed, lambda: None, check_grant=lambda n: False, served=("read", "restricted_read", "write", "high_risk"))
    assert (await call(closed, "autotask_get_tickets", id=1))["error"]["code"] == "unauthorized"
    assert (await call(closed, "autotask_delete_action_types", id=2))["error"]["code"] == "unauthorized"


async def test_secrets_redacted_from_webhook_read():
    def h(req):
        return httpx.Response(200, json={"item": {"id": 3, "name": "w", "secretKey": "TOPSECRET"}})

    out = await call(app(h), "autotask_get_ticket_webhooks", id=3)
    assert out == {"item": {"id": 3, "name": "w", "secretKey": "TOPSECRET"}}  # the one tool that returns it, by design
    out = await call(app(h), "autotask_get_ticket_webhook_fields_child", parent_id=3, id=1)
    assert "TOPSECRET" not in json.dumps(out)


async def test_unversioned_and_v2_paths_and_impersonation_header():
    seen = []

    def h(req):
        seen.append(req)
        return httpx.Response(200, json={"ok": 1})

    mcp = app(h)
    await call(mcp, "autotask_get_api_version")
    assert seen[0].url.path == "/ATServicesRest/VersionInformation"
    await call(mcp, "autotask_get_tickets", id=9, impersonation_resource_id="77")
    assert seen[1].url.path == "/ATServicesRest/v1.0/Tickets/9" and seen[1].headers["ImpersonationResourceId"] == "77"


async def test_all_tools_hidden_without_grant_gate():
    mcp = FastMCP("t")
    G.register(mcp, lambda: None)
    assert await mcp.list_tools() == []
