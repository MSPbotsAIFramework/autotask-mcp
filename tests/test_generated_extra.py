"""T-725 retrofit tests: network errors/timeouts return an error envelope (never raise); the GET-typed state change
(TimeOffRequests Approve) is high_risk, needs confirm and is not retried; class assertions for the reclassified operations."""
import json

import httpx
import pytest

from test_generated import BY, OPS, _app, _args, _ann_get, _get_tool, _no_sleep, _text, respx  # noqa: F401

READ_OP = "autotask_get_company"
APPROVE = "autotask_list_time_off_requests_approve_child"


def _op(method, path):
    return next(o for o in OPS if o["method"] == method and o["path"].endswith(path))


def _patch_send(monkeypatch, exc):
    calls = []

    async def send(self, request, **kw):
        calls.append(request)
        raise exc

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return calls


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [httpx.ReadTimeout("t"), httpx.ConnectError("c")])
@pytest.mark.parametrize("path_m", [("GET", "/v1.0/Companies/{id}"), ("POST", "/v1.0/Tickets"), ("DELETE", "/v1.0/ComanagedAssociations/{id}")])
async def test_network_error_returns_envelope(monkeypatch, exc, path_m):
    op = _op(*path_m)
    calls = _patch_send(monkeypatch, exc)
    out = _text(await _app().call_tool(op["name"], _args(op)))
    err = json.loads(out)["error"]  # an envelope, not "Error executing tool ..."
    assert err["code"] == "upstream_error"
    write = op["cls"] in ("write", "high_risk")
    assert err["retryable"] is (not write)
    if write:
        assert len(calls) == 1  # a write is never sent twice


def test_reclassified_operations():
    want = {
        ("GET", "/v1.0/TimeOffRequests/{parentId}/Approve"): "high_risk",
        ("GET", "/v1.0/Companies/{parentId}/Contacts"): "restricted_read",
        ("GET", "/v1.0/Companies/{parentId}/Contacts/{id}"): "restricted_read",
        ("POST", "/v1.0/Tickets/{parentId}/ChangeRequestApprovals"): "high_risk",
        ("POST", "/v1.0/ComanagedAssociations"): "high_risk",
        ("PUT", "/v1.0/ComanagedAssociations"): "high_risk",
        ("PATCH", "/v1.0/ComanagedAssociations"): "high_risk",
    }
    for (m, p), cls in want.items():
        assert _op(m, p)["cls"] == cls, (m, p)


@pytest.mark.asyncio
async def test_approve_is_confirm_gated_and_not_retried(monkeypatch):
    op = _op("GET", "/v1.0/TimeOffRequests/{parentId}/Approve")
    tool = await _get_tool(_app(), op["name"])
    assert tool.meta["requiresExplicitGrant"] is True
    assert _ann_get(tool, "readOnlyHint") is False
    a = _args(op)
    assert a["confirm"] is True
    a["confirm"] = False
    calls = _patch_send(monkeypatch, httpx.ReadTimeout("t"))
    assert "invalid_argument" in _text(await _app().call_tool(op["name"], a))
    assert not calls  # no confirm, no request
    a["confirm"] = True
    with respx.mock() as mock:
        route = mock.route(method="GET", path=op["path"].replace("{parentId}", "7")).mock(
            return_value=httpx.Response(503, json={"message": "boom"}))
        a2 = {k: v for k, v in a.items()}
        data = json.loads(_text(await _app().call_tool(op["name"], a2)))
    assert data["error"]["retryable"] is False
    assert route.call_count == 1  # 5xx on a state change is not retried
