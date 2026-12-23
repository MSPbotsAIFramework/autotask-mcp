"""All four classes are registered behind the grant; tools that return a secret say so first and keep it to themselves."""
import json
import logging

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from autotask_mcp.config import Settings
from autotask_mcp.credentials import Credentials
from autotask_mcp.tools import explicit, generated
from autotask_mcp.tools.generated_client import GenClient
from autotask_mcp.tools.generated_ops import EXCLUDED, OPS
from autotask_mcp.tools.generated_rows import shape

CREDS = Credentials("u@example.com", "s", "code", "https://webservices5.autotask.net")
BY = {o["name"]: o for o in OPS}
SECRET = sorted(generated.SECRET_TOOLS)
PLAIN = "PLAINTEXT-VALUE-9f3"
ROW = {"id": 1, "name": "n", "secretKey": PLAIN, "password": PLAIN, "secret": PLAIN, "authToken": PLAIN, "token": PLAIN,
       "apiKey": PLAIN, "expiration": "2026-12-31T00:00:00"}


def test_served_and_never_served():
    assert generated.SERVED == ("read", "restricted_read", "write", "high_risk")
    assert generated.NEVER_SERVED == frozenset()


def test_counts():
    registered = [o for o in OPS if o["name"] not in EXCLUDED]
    by_cls = {c: len([o for o in registered if o["cls"] == c]) for c in generated.SERVED}
    assert by_cls == {"read": 362, "restricted_read": 583, "write": 215, "high_risk": 365}
    assert len([o for o in registered if o["method"] == "DELETE"]) == 117
    assert len(SECRET) == 17


def registered():
    mcp = FastMCP("t")
    generated.register(mcp, lambda: None, check_grant=explicit.opened)
    return {t.name: t for t in mcp._tool_manager.list_tools()}


def test_every_class_is_registered_with_the_grant_mark():
    tools = registered()
    for o in OPS:
        if o["name"] in EXCLUDED:
            assert o["name"] not in tools
            continue
        assert tools[o["name"]].meta[explicit.MARK] is True, o["name"]
    assert {BY[n]["cls"] for n in tools} == set(generated.SERVED)


def test_secret_tools_are_restricted_and_say_so_first():
    tools = registered()
    assert set(SECRET) <= set(BY)
    for n in SECRET:
        assert BY[n]["cls"] in ("restricted_read", "high_risk"), n
        assert tools[n].description.startswith("Returns a password / secret in plain text."), n
        assert tools[n].annotations.readOnlyHint is True and tools[n].annotations.destructiveHint is False, n
    for n, t in tools.items():
        if n not in SECRET:
            assert "plain text" not in t.description.split(".")[0], n


def build(op, outcome, seen):
    def handler(request):
        seen.append(request)
        return outcome(request) if callable(outcome) else outcome

    factory = lambda: GenClient(CREDS, Settings(max_retries=0, call_budget_seconds=10), httpx.MockTransport(handler))  # noqa: E731
    return generated._build_fn(op, factory, lambda n: True, None, shape)


def args_for(op):
    out = {p["py"]: (7 if p["type"] == "integer" else "7") for p in op["params"] if p["req"]}
    if op["body"]:
        out["body"] = {"Filter": [{"op": "gte", "field": "id", "value": 0}]}
    return out


def _keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _keys(v)


def payload(op):
    if op["path"].endswith("/query"):
        return {"items": [dict(ROW)], "pageDetails": {}}
    return {"item": dict(ROW)} if "{id}" in op["path"] else dict(ROW)


@pytest.mark.parametrize("name", SECRET)
async def test_a_secret_tool_returns_only_its_own_secret_fields(name):
    op, seen = BY[name], []
    text = await build(op, httpx.Response(200, json=payload(op)), seen)(**args_for(op))
    out = json.loads(text)
    flat = json.dumps(out)
    shown = {k.lower() for k in json.dumps(out) and _keys(out)}
    assert generated.SECRET_TOOLS[name] <= shown, name
    assert PLAIN in flat
    assert shown & {"secretkey", "password", "secret", "authtoken", "token", "apikey"} == generated.SECRET_TOOLS[name], name


@pytest.mark.parametrize("name", SECRET)
async def test_a_secret_tool_does_not_leak_into_errors_or_logs(name, caplog):
    op = BY[name]
    for status in (400, 401, 404, 500, 429):
        seen = []
        with caplog.at_level(logging.DEBUG):
            text = await build(op, httpx.Response(status, json={"message": "no", "item": ROW}), seen)(**args_for(op))
        assert PLAIN not in text, (name, status)
    assert PLAIN not in caplog.text


@pytest.mark.parametrize("name", [n for n in SECRET if n.startswith("autotask_query_")])
async def test_a_secret_cannot_be_filtered_or_picked_with_include_fields(name):
    op = BY[name]
    for body in ({"Filter": [{"op": "contains", "field": "secretKey", "value": "a"}]},
                 {"Filter": [{"op": "gte", "field": "id", "value": 0}], "IncludeFields": ["password"]}):
        seen = []
        out = json.loads(await build(op, httpx.Response(200, json=payload(op)), seen)(body=body))
        assert out["error"]["code"] == "invalid_argument" and not seen


async def test_no_other_tool_returns_a_secret_field():
    others = [o for o in OPS if o["name"] not in generated.SECRET_TOOLS and o["name"] not in EXCLUDED and o["method"] in ("GET", "POST")
              and o["cls"] in ("read", "restricted_read")]
    assert len(others) > 800
    for op in others[::7]:
        seen = []
        data = payload(op)
        text = await build(op, httpx.Response(200, json=data), seen)(**args_for(op))
        assert PLAIN not in text, op["name"]
    assert PLAIN not in generated.render({"item": ROW, "items": [ROW], "x": {"y": ROW}})


def test_secret_tool_tail_does_not_claim_secrets_are_withheld():
    tools = registered()
    for n in SECRET:
        assert "secrets are withheld" not in tools[n].description, n
        assert "in plain text" in tools[n].description.split("[sensitive data", 1)[1], n
    assert "secrets are withheld" not in "".join(t.description for n, t in tools.items() if n in SECRET)


def test_creates_are_not_destructive_but_deletes_and_overwrites_are():
    tools = registered()
    for o in OPS:
        if o["name"] in EXCLUDED or o["cls"] not in ("write", "high_risk"):
            continue
        a = tools[o["name"]].annotations
        if o["method"] == "DELETE":
            assert a.destructiveHint is True and a.readOnlyHint is False, o["name"]
        if o["name"] in generated.ADDITIVE:
            assert a.destructiveHint is False and "may delete" not in tools[o["name"]].description, o["name"]
        if o["method"] in ("PUT", "PATCH"):
            assert a.destructiveHint is True, o["name"]
    assert len(generated.ADDITIVE) == 84


@pytest.mark.parametrize("field", ["rmmDeviceUrl", "paymentUrl"])
async def test_remote_and_payment_links_are_withheld_everywhere(field):
    assert field.lower() in generated.DROP_FIELDS
    row = {"id": 1, field: "https://x.example/" + PLAIN, "name": "n"}
    assert PLAIN not in generated.render({"items": [row], "item": row})
    q = BY["autotask_query_configuration_items"]
    for body in ({"Filter": [{"op": "contains", "field": field, "value": "a"}]},
                 {"Filter": [{"op": "gte", "field": "id", "value": 0}], "IncludeFields": [field]}):
        seen = []
        out = json.loads(await build(q, httpx.Response(200, json={"items": [row]}), seen)(body=body))
        assert out["error"]["code"] == "invalid_argument" and not seen
    c = BY["autotask_count_configuration_items"]
    seen = []
    out = json.loads(await build(c, httpx.Response(200, json={"queryCount": 1}), seen)(body={"Filter": [{"op": "eq", "field": field, "value": "a"}]}))
    assert out["error"]["code"] == "invalid_argument" and not seen
