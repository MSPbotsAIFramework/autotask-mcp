# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""Generated tools shipped switched off, over HTTP as a gateway or the Context Engine calls this server."""
import httpx
import pytest
from starlette.testclient import TestClient

from autotask_mcp.config import Settings
from autotask_mcp.server import create_app
from autotask_mcp.tools import explicit
from autotask_mcp.tools.generated_ops import EXCLUDED, OPS

OPEN = {explicit.HEADER: "1"}
CREDS = {
    "X-Api-Key": "api-user@example.com",
    "X-Api-Secret": "secret",
    "X-Integration-Code": "code",
    "X-Api-Url": "https://webservices99.autotask.net/ATServicesRest/",
    "Accept": "application/json, text/event-stream",
}
READS = {op["name"] for op in OPS if op["cls"] == "read"}
ALL = {op["name"] for op in OPS if op["name"] not in EXCLUDED}


def _rpc_client(app, sent):
    def call(method, params=None, headers=None):
        r = app.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers={**CREDS, **(headers or {})},
        )
        assert r.status_code == 200, r.text
        return r.json()["result"]

    call.sent = sent
    return call


@pytest.fixture
def rpc(monkeypatch):
    sent = []

    async def send(client, request, **kw):
        sent.append(request)
        return httpx.Response(200, json={"items": [], "pageDetails": {"count": 0}}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    with TestClient(create_app(Settings(max_retries=0, call_budget_seconds=10), check_grant=explicit.opened)) as app:
        yield _rpc_client(app, sent)


@pytest.fixture
def before(monkeypatch):
    """The tool list of the server as it was before the switch: no check_grant, so no generated tool at all."""
    with TestClient(create_app(Settings(max_retries=0, call_budget_seconds=10))) as app:
        yield _rpc_client(app, [])


def tools(result):
    return {t["name"]: t for t in result["tools"]}


def test_listed_only_with_the_header(rpc, before):
    original = tools(before("tools/list"))
    plain = tools(rpc("tools/list"))
    assert plain == original  # without the header the list is exactly what it was
    after = tools(rpc("tools/list", headers=OPEN))
    new = set(after) - set(plain)
    assert new == ALL - set(plain)  # every class is registered, all behind the header
    assert READS - set(plain) <= new
    assert all(after[n]["_meta"][explicit.MARK] is True for n in new)
    assert {n: after[n] for n in plain} == plain  # the tools in use are listed exactly as before


def test_a_generated_tool_is_refused_without_the_header(rpc):
    name = next(op["name"] for op in OPS if op["cls"] == "read" and op["method"] == "GET" and not any(p["req"] for p in op["params"]))
    refused = rpc("tools/call", {"name": name, "arguments": {}})
    assert refused["isError"] and "Unknown tool" in refused["content"][0]["text"]
    assert not rpc.sent  # nothing reached the vendor
    ok = rpc("tools/call", {"name": name, "arguments": {}}, OPEN)
    assert not ok.get("isError")
    assert len(rpc.sent) == 1


@pytest.mark.parametrize("cls", ["read", "restricted_read", "write", "high_risk"])
def test_every_class_is_listed_only_with_the_header_and_refused_without(rpc, cls):
    names = [op["name"] for op in OPS if op["cls"] == cls and op["name"] not in EXCLUDED]
    assert names
    assert not set(names) & set(tools(rpc("tools/list")))
    listed = tools(rpc("tools/list", headers=OPEN))
    assert set(names) <= set(listed)
    assert all(listed[n]["_meta"][explicit.MARK] is True for n in names)
    for name in names[:50]:
        refused = rpc("tools/call", {"name": name, "arguments": {}})
        assert refused["isError"] and "Unknown tool" in refused["content"][0]["text"]
    assert not rpc.sent
