"""Generated change tools (write, high_risk) and restricted reads, tested against a fake upstream.

All four classes are registered (SERVED), each behind the explicit-grant header.
"""
import json
import re

import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from starlette.testclient import TestClient

from autotask_mcp import api
from autotask_mcp.config import Settings
from autotask_mcp.credentials import Credentials
from autotask_mcp.server import create_app
from autotask_mcp.tools import explicit, generated
from autotask_mcp.tools.generated_client import GenClient
from autotask_mcp.tools.generated_ops import ACK_ID, DROP_FIELDS, EXCLUDED, FIELDS, OPS
from autotask_mcp.tools.generated_rows import shape

ALL = ("read", "restricted_read", "write", "high_risk")
CHANGES = [op for op in OPS if op["cls"] in ("write", "high_risk") and op["name"] not in EXCLUDED]
RESTRICTED = [op for op in OPS if op["cls"] == "restricted_read"]
WRITE, HIGH = 215, 367
RQ = [op for op in RESTRICTED if op["path"].endswith(("/query", "/query/count"))]
CREDS = Credentials("u@example.com", "s", "code", "https://webservices5.autotask.net")
HTML = {"content-type": "text/html"}
SENT = [httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError]


def test_counts():
    cls = {c: len([o for o in OPS if o["cls"] == c]) for c in ("write", "high_risk", "restricted_read")}
    assert cls == {"write": WRITE, "high_risk": HIGH, "restricted_read": len(RESTRICTED)}
    assert len(CHANGES) == WRITE + HIGH - len(EXCLUDED)


def args_for(op):
    out = {}
    for p in op["params"]:
        if p["req"]:
            out[p["py"]] = 7 if p["type"] == "integer" else "7"
    if op["body"]:
        out["body"] = {"id": 7, "a": 1}
    return out


def make(op, outcome, seen, grant=True):
    def handler(request):
        seen.append(request)
        if isinstance(outcome, httpx.Response):
            return outcome
        if isinstance(outcome, int):
            return httpx.Response(outcome, text="vendor says no", headers={"Retry-After": "0", "Location": "https://elsewhere.example/x"})
        raise outcome("boom", request=request)

    settings = Settings(max_retries=2, call_budget_seconds=10)
    factory = lambda: GenClient(CREDS, settings, httpx.MockTransport(handler))  # noqa: E731
    return generated._build_fn(op, factory, (lambda n: True) if grant else (lambda n: False), None, shape)


async def run(op, outcome, args=None):
    seen = []
    out = json.loads(await make(op, outcome, seen)(**(args or args_for(op))))
    return out, seen


# ---- 2: switched off by default

def test_all_change_tools_are_off_by_default_in_the_served_set():
    assert generated.SERVED == ("read", "restricted_read", "write", "high_risk")
    mcp = FastMCP("t")
    generated.register(mcp, lambda: None, check_grant=explicit.opened)
    names = {t.name for t in mcp._tool_manager.list_tools()}
    assert {o["name"] for o in OPS if o["cls"] != "read" and o["name"] not in EXCLUDED} <= names  # every class is registered ...
    assert all(t.meta[explicit.MARK] is True for t in mcp._tool_manager.list_tools() if t.name in {o["name"] for o in OPS})  # ... behind the grant


async def test_a_tool_without_a_grant_does_nothing():
    op = CHANGES[0]
    seen = []
    out = json.loads(await make(op, 200, seen, grant=False)(**args_for(op)))
    assert out["error"]["code"] == "unauthorized" and not seen


@pytest.fixture
def served_all(monkeypatch):
    monkeypatch.setitem(generated.register.__kwdefaults__, "served", ALL)


@pytest.fixture
def rpc(monkeypatch, served_all):
    sent = []

    async def send(client, request, **kw):
        sent.append(request)
        return httpx.Response(200, json={"itemId": 5}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    headers = {
        "X-Api-Key": "api-user@example.com", "X-Api-Secret": "secret", "X-Integration-Code": "code",
        "X-Api-Url": "https://webservices99.autotask.net/ATServicesRest/", "Accept": "application/json, text/event-stream",
    }
    with TestClient(create_app(Settings(max_retries=0, call_budget_seconds=10), check_grant=explicit.opened)) as app:
        def call(method, params=None, extra=None):
            r = app.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers={**headers, **(extra or {})})
            assert r.status_code == 200, r.text
            return r.json()["result"]

        call.sent = sent
        yield call


def test_listed_and_callable_only_with_the_header(rpc):
    plain = {t["name"] for t in rpc("tools/list")["tools"]}
    opened = {t["name"]: t for t in rpc("tools/list", extra={explicit.HEADER: "1"})["tools"]}
    new = set(opened) - plain
    assert {o["name"] for o in OPS if o["name"] not in EXCLUDED} <= new | plain
    assert not plain & {o["name"] for o in OPS}
    assert all(opened[n]["_meta"][explicit.MARK] is True for n in new)
    assert not set(opened) & set(EXCLUDED)
    closed = [o for o in OPS if o["cls"] != "read"]
    for op in closed[:: max(1, len(closed) // 40)]:
        refused = rpc("tools/call", {"name": op["name"], "arguments": args_for(op)})
        assert refused["isError"] and "Unknown tool" in refused["content"][0]["text"]
    assert not rpc.sent
    op = next(o for o in CHANGES if o["name"] == "autotask_create_tickets")
    ok = rpc("tools/call", {"name": op["name"], "arguments": {"body": {"title": "x"}}}, {explicit.HEADER: "1"})
    assert not ok.get("isError") and json.loads(ok["content"][0]["text"]) == {"itemId": 5}
    assert len(rpc.sent) == 1 and rpc.sent[0].method == "POST"


def test_no_confirm_parameter_and_every_description_is_honest(served_all):
    mcp = FastMCP("t")
    generated.register(mcp, lambda: None, check_grant=explicit.opened)
    tools = {t.name: t for t in mcp._tool_manager.list_tools()}
    for op in OPS:
        if op["name"] in EXCLUDED:
            assert op["name"] not in tools
            continue
        t = tools[op["name"]]
        assert "confirm" not in t.parameters["properties"] and "confirm" not in t.description.lower()
        if op["cls"] != "read":
            assert t.description.endswith("[not yet tested with a live account]"), op["name"]
        if op["cls"] in ("write", "high_risk"):
            d = t.description
            assert (t.annotations.readOnlyHint is False) and (op["method"] != "DELETE" or t.annotations.destructiveHint is True)  # the method is in the annotations
            if op["name"] in generated_notes_special():
                continue
            m = op["method"]
            assert {"POST": "Creates", "PUT": "Replaces", "PATCH": "Updates only", "DELETE": "Deletes"}[m] in d, op["name"]
            if m == "DELETE":
                assert "Permanent" in d or "create it again" in d, op["name"]
            if m == "PUT":
                assert "cleared or reset" in d, op["name"]
            if m == "POST":
                assert "Not idempotent" in d and "itemId" in d, op["name"]
    assert len({t.name for t in tools.values()}) == len(tools)


def generated_notes_special():
    from autotask_mcp.tools.generated_notes import SPECIAL

    return SPECIAL


def test_special_calls_say_what_they_do():
    from autotask_mcp.tools.generated_notes import describe

    by = {o["name"]: o for o in OPS}
    assert "Approves" in describe(by["autotask_create_time_off_requests_approve_child"])
    assert "Takes a contact off" in describe(by["autotask_delete_invoice_contact_recipient"])
    assert "Permanent" in describe(next(o for o in OPS if o["method"] == "DELETE" and o["cls"] == "high_risk" and "Attachments" in o["oid"]))


def test_required_fields_are_listed_for_creates():
    mcp = FastMCP("t")
    generated.register(mcp, lambda: None, check_grant=explicit.opened, served=ALL)
    d = next(t.description for t in mcp._tool_manager.list_tools() if t.name == "autotask_create_tickets")
    assert "companyID" in d and "title" in d


# ---- 1/4/5: a change is sent once and its outcome is reported as it is

def test_every_change_matches_its_route_in_the_table():
    for op in CHANGES:
        assert set(re.findall(r"\{(\w+)\}", op["path"])) == {p["wire"] for p in op["params"] if p["loc"] == "path"}, op["name"]
        assert (op["body"] is not None) == (op["method"] in ("POST", "PUT", "PATCH") and op["oid"] not in {"TimeOffRequestsApproveChild_CreateEntity"}), op["name"]
        assert op["path"].startswith("/ATServicesRest/")


async def test_every_change_goes_to_its_route_once_with_its_body():
    for op in CHANGES:
        body = {"itemId": 9} if op["name"] in ACK_ID else {"ok": 1}
        out, seen = await run(op, httpx.Response(200, json=body))
        assert out == body or out == {"itemId": 9}, op["name"]
        assert len(seen) == 1
        r = seen[0]
        want = re.sub(r"\{\w+\}", "7", op["path"])
        assert r.method == op["method"] and r.url.path == want, op["name"]
        assert r.headers["ApiIntegrationCode"] == "code" and r.headers["UserName"] == "u@example.com"
        if op["body"]:
            assert json.loads(r.content) == {"id": 7, "a": 1}
        assert not r.url.query


@pytest.mark.parametrize("code", [301, 302, 307, 308, 408, 500, 502, 503, 504])
async def test_unclear_answers_say_check_first(code):
    for op in CHANGES:
        out, seen = await run(op, code)
        e = out["error"]
        assert len(seen) == 1, (op["name"], code)
        assert e["retryable"] is False and "may already have been carried out" in e["message"], (op["name"], code)


@pytest.mark.parametrize("exc", SENT)
async def test_a_broken_connection_after_sending_is_unclear(exc):
    for op in CHANGES:
        out, seen = await run(op, exc)
        assert len(seen) == 1 and out["error"]["retryable"] is False and "may already have been carried out" in out["error"]["message"], op["name"]


async def test_a_429_was_not_carried_out_and_can_be_sent_again():
    for op in CHANGES:
        out, seen = await run(op, 429)
        e = out["error"]
        assert len(seen) == 1 and e["code"] == "rate_limited" and e["retryable"] is True and e["http_status"] == 429, op["name"]
        assert "Nothing was changed" in e["message"] and "may already" not in e["message"]


@pytest.mark.parametrize("code", [400, 401, 403, 404, 409, 422])
async def test_a_refusal_gives_the_vendor_reason(code):
    for op in CHANGES:
        out, seen = await run(op, code)
        e = out["error"]
        assert len(seen) == 1 and e["retryable"] is False and "may already" not in e["message"], op["name"]
        if code not in (401,):
            assert "vendor says no" in e["message"], (op["name"], code)


async def test_a_validation_error_sent_as_500_gives_the_reason():
    ans = httpx.Response(500, json={"errors": ["title is required"]})
    for op in CHANGES[::7]:
        out, _ = await run(op, ans)
        assert out["error"]["code"] == "invalid_argument" and "title is required" in out["error"]["message"] and "may already" not in out["error"]["message"]


@pytest.mark.parametrize("answer", [(b"", {}), (b"  ", {}), (b"<html>login</html>", HTML), (b"OK", {})])
async def test_an_answer_without_a_record_is_not_a_success(answer):
    for op in CHANGES:
        out, seen = await run(op, httpx.Response(200, content=answer[0], headers=answer[1]))
        assert len(seen) == 1 and "may already have been carried out" in out["error"]["message"], op["name"]


async def test_an_answer_without_the_record_id_is_not_a_success():
    assert ACK_ID
    for op in CHANGES:
        if op["name"] in ACK_ID:
            for body in ({}, {"itemId": None}, [], {"id": 3}):
                out, _ = await run(op, httpx.Response(200, json=body))
                assert "error" in out and "without the id" in out["error"]["message"] and out["error"]["retryable"] is False, op["name"]


async def test_no_content_is_a_success_for_a_delete():
    for op in CHANGES:
        if op["method"] == "DELETE" and op["name"] not in ACK_ID:
            out, _ = await run(op, httpx.Response(204))
            assert out == {"ok": True}


async def test_not_sent_connection_errors_are_not_called_unclear():
    for op in CHANGES[::5]:
        for exc in (httpx.ConnectError, httpx.ConnectTimeout):
            out, seen = await run(op, exc)
            assert len(seen) == 1 and "may already" not in out["error"]["message"] and out["error"]["retryable"] is False


async def test_a_bad_path_value_never_reaches_autotask():
    op = next(o for o in CHANGES if o["name"] == "autotask_delete_ticket_notes" or o["method"] == "DELETE")
    pid = next(p["py"] for p in op["params"] if p["loc"] == "path")
    for bad in ("..", "a/b", ""):
        args = {**args_for(op), pid: bad}
        out, seen = await run(op, 200, args)
        assert out["error"]["code"] == "invalid_argument" and not seen


# ---- 3: nothing withheld comes back, and nothing in a change reads it

async def test_a_change_answer_loses_withheld_and_secret_keys():
    op = next(o for o in CHANGES if o["name"] == "autotask_create_tickets")
    body = {"itemId": 4, "unitCost": 3, "rate": 1, "password": "S", "secretKey": "S", "userDefinedFields": [{"name": "x", "value": "S"}], "notes": "S"}
    out, _ = await run(op, httpx.Response(200, json=body))
    assert out == {"itemId": 4}


def test_the_withheld_cost_and_rate_fields_of_every_restricted_entity():
    known = {"priceCostMethod", "exchangeRate", "calculateTaxSeparately", "displaySeparateLineItemForEachTax", "costType", "usesInternalCurrencyPrice"}
    held = {f.lower() for f in DROP_FIELDS}
    ents = {o["path"].split("/")[3] for o in RQ}
    left = {
        f"{e}.{f}" for e in ents for f in FIELDS[e].split()
        if re.search(r"cost|(?<!tax)(?<!exchange)rate(?!d|s|g)|margin|markup|salary|payroll|hourly", f, re.I)
        and not re.search(r"corporate|separate|generate|operat|integrat", f, re.I) and f not in known and f.lower() not in held
        and not generated.DROP_PATTERN.search(f)
    }
    assert left == set()


@pytest.mark.parametrize("op", RQ, ids=lambda o: o["name"])
async def test_a_restricted_query_cannot_filter_sort_or_ask_for_a_withheld_field(op):
    entity = op["path"].split("/")[3]
    held = {f.lower() for f in DROP_FIELDS}
    names = [f for f in FIELDS[entity].split() if f.lower() in held or generated.DROP_PATTERN.search(f)] + ["userDefinedFields", "WiFi PSK"]
    for name in names:
        cond = {"op": "gt", "field": name, "value": 1}
        bodies = [{"Filter": [cond]}, {"Filter": [{"op": "or", "items": [{"op": "gte", "field": "id", "value": 0}, cond]}]}]
        if op["path"].endswith("/query"):
            bodies.append({"Filter": [{"op": "gte", "field": "id", "value": 0}], "IncludeFields": ["id", name]})
        for body in bodies:
            out, seen = await run(op, 200, {"body": body})
            assert out["error"]["code"] == "invalid_argument" and "withheld" in out["error"]["message"] and not seen, (op["name"], name)
    out, seen = await run(op, 200, {"body": {"Filter": [{"op": "gte", "field": "id", "value": 0, "udf": True}]}})
    assert "error" in out and not seen


@pytest.mark.parametrize("op", [o for o in RQ if o["path"].endswith("/query") and o["name"] not in generated.SECRET_TOOLS], ids=lambda o: o["name"])
async def test_a_restricted_query_answer_is_trimmed_and_pages(op):
    row = {"id": 1, "cost": 5, "rate": 6, "unitCost": 7, "password": "S", "userDefinedFields": [{"name": "k", "value": "S"}], "name": "ok"}
    data = {"items": [{**row, "id": i} for i in range(1, 51)], "pageDetails": {"nextPageUrl": "https://x"}}
    out, seen = await run(op, httpx.Response(200, json=data), {"body": {"Filter": [{"op": "gte", "field": "id", "value": 0}]}})
    assert len(seen) == 1 and seen[0].method == "POST"
    assert "cost" not in json.dumps(out) and "password" not in json.dumps(out) and "userDefinedFields" not in json.dumps(out)
    assert out["page"]["returned"] >= 1 and ("next" in out["page"] or out["page"]["returned"] == 50)
    sent = json.loads(seen[0].content)
    assert sent["MaxRecords"] <= generated.MAX_ITEMS


async def test_a_restricted_read_is_sent_once_as_a_read_and_retried_like_one():
    op = next(o for o in RESTRICTED if o["method"] == "GET")
    out, seen = await run(op, 503)
    assert len(seen) == 3 and out["error"]["retryable"] is True


async def test_restricted_get_answers_lose_withheld_values_and_file_bodies():
    op = next(o for o in RESTRICTED if o["name"] == "autotask_get_ticket_attachments")
    out, _ = await run(op, httpx.Response(200, json={"item": {"id": 1, "title": "t", "data": "QUJD" * 5000, "unitCost": 1, "secret": "S"}}))
    assert out == {"item": {"id": 1, "title": "t", "data": "[omitted: 20000 characters of file content; this tool does not return file bodies]"}}


async def test_restricted_lists_go_on_where_they_stopped():
    op = next(o for o in RESTRICTED if o["name"].startswith("autotask_list_") and o["name"].endswith("_child"))
    rows = [{"id": i, "name": "n" * 300} for i in range(1, 121)]
    out, _ = await run(op, httpx.Response(200, json={"items": rows, "pageDetails": {}}), {"parent_id": 1, "limit": 30})
    assert out["page"]["total"] == 120 and "offset=30" in out["page"]["next"]


def test_withheld_lists_cover_the_secret_pattern():
    for key in ("secretKey", "password", "apiKey", "token"):
        assert generated.slim({key: "S", "id": 1}) == {"id": 1}


def test_excluded_calls_are_not_registered(served_all):
    mcp = FastMCP("t")
    generated.register(mcp, lambda: None, check_grant=explicit.opened)
    names = {t.name for t in mcp._tool_manager.list_tools()}
    assert EXCLUDED and not names & set(EXCLUDED)
