"""Independent checks of the change / restricted-read tools: served set unchanged, outcome wordings, withheld data."""
import json
import subprocess
import sys
import textwrap

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from autotask_mcp.config import Settings
from autotask_mcp.credentials import Credentials
from autotask_mcp.tools import explicit, generated
from autotask_mcp.tools.generated_client import GenClient
from autotask_mcp.tools.generated_ops import ACK_ID, EXCLUDED, OPS
from autotask_mcp.tools.generated_rows import shape

CREDS = Credentials("u@example.com", "s", "code", "https://webservices5.autotask.net")
BY = {o["name"]: o for o in OPS}
CHANGES = [o for o in OPS if o["cls"] in ("write", "high_risk") and o["name"] not in EXCLUDED]


def build(name, outcome, seen):
    def handler(request):
        seen.append(request)
        if isinstance(outcome, httpx.Response):
            return outcome
        if isinstance(outcome, int):
            return httpx.Response(outcome, text="vendor reason", headers={"Location": "https://evil.example/x"})
        raise outcome("boom", request=request)

    factory = lambda: GenClient(CREDS, Settings(max_retries=2, call_budget_seconds=10), httpx.MockTransport(handler))  # noqa: E731
    return generated._build_fn(BY[name], factory, lambda n: True, None, shape)


async def run(name, outcome, args):
    seen = []
    return json.loads(await build(name, outcome, seen)(**args)), seen


CREATE = ("autotask_create_tickets", {"body": {"title": "x"}})
DELETE = ("autotask_delete_tags", {"id": 3})
PATCH = ("autotask_update_tickets", {"body": {"id": 1, "title": "x"}})


@pytest.mark.parametrize("name,args", [CREATE, DELETE, PATCH])
@pytest.mark.parametrize("what", [301, 302, 307, 500, 502, 503, 504, 408, httpx.ReadTimeout, httpx.RemoteProtocolError,
                                  httpx.Response(200, content=b""), httpx.Response(200, content=b"<html>")])
async def test_unclear(name, args, what):
    out, seen = await run(name, what, args)
    assert len(seen) == 1 and out["error"]["retryable"] is False
    assert "may already have been carried out" in out["error"]["message"] and "Check" in out["error"]["message"]


@pytest.mark.parametrize("name,args", [CREATE, DELETE, PATCH])
async def test_429_and_4xx(name, args):
    out, seen = await run(name, 429, args)
    assert len(seen) == 1 and out["error"]["retryable"] is True and "Nothing was changed" in out["error"]["message"]
    for code in (400, 403, 404, 409, 422):
        out, seen = await run(name, code, args)
        assert len(seen) == 1 and out["error"]["retryable"] is False and "vendor reason" in out["error"]["message"]
    out, seen = await run(name, httpx.Response(500, json={"errors": ["Title is required."]}), args)
    assert "Title is required." in out["error"]["message"] and out["error"]["retryable"] is False and len(seen) == 1


async def test_normal_answers_are_success():
    for name, args in (CREATE, PATCH):
        out, seen = await run(name, httpx.Response(200, json={"itemId": 12345}), args)
        assert out == {"itemId": 12345} and len(seen) == 1
        out, _ = await run(name, httpx.Response(201, json={"itemId": 12345}), args)
        assert out == {"itemId": 12345}
    out, _ = await run(*DELETE[:1], httpx.Response(200, json={"itemId": 3}), DELETE[1])
    assert "error" not in out
    out, _ = await run(DELETE[0], httpx.Response(204), DELETE[1])
    assert out == {"ok": True}


@pytest.mark.parametrize("body", [{}, {"itemId": None}, {"itemId": ""}, {"id": 5}, [], "x"])
async def test_2xx_without_item_id_is_unknown(body):
    out, _ = await run(*CREATE[:1], httpx.Response(200, json=body), CREATE[1])
    assert "may already have been carried out" in out["error"]["message"] and out["error"]["retryable"] is False


async def test_204_on_a_create_is_unknown():
    out, _ = await run(CREATE[0], httpx.Response(204), CREATE[1])
    assert "may already" in out["error"]["message"]


def test_no_write_path_is_a_query_path():
    assert not [o["name"] for o in CHANGES if o["path"].rstrip("/").lower().endswith(("/query", "/count"))]


def test_no_confirm_param_and_untested_tag():
    mcp = FastMCP("t")
    generated.register(mcp, lambda: None, check_grant=explicit.opened, served=("read", "restricted_read", "write", "high_risk"))
    tools = {t.name: t for t in mcp._tool_manager.list_tools()}
    for o in OPS:
        if o["cls"] == "read" or o["name"] in EXCLUDED:
            continue
        t = tools[o["name"]]
        assert "confirm" not in json.dumps(t.parameters).lower() and "confirm" not in t.description.lower().replace("confirmed", "")
        assert t.description.endswith("[not yet tested with a live account]") or "[not yet tested with a live account]" in t.description
        assert t.meta["requiresExplicitGrant"] is True
    assert not set(EXCLUDED) & set(tools)


HEAD_DUMP = textwrap.dedent("""
    import sys, json, asyncio
    sys.path.insert(0, sys.argv[1] + "/src")
    from mcp.server.fastmcp import FastMCP
    from autotask_mcp.tools import generated as G, generated_rows
    m = FastMCP("x")
    G.register(m, lambda: None, check_grant=lambda n: True, shape=generated_rows.shape, served=("read",))
    ts = asyncio.run(m.list_tools())
    print(json.dumps(sorted((t.model_dump(mode="json") for t in ts), key=lambda t: t["name"]), sort_keys=True))
""")


def test_served_tools_identical_to_head(tmp_path):
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, cwd=".").stdout.strip()
    head = tmp_path / "head"
    head.mkdir()
    arc = subprocess.run(["git", "archive", "c79c1c9", "src"], capture_output=True, cwd=root)
    if arc.returncode:
        pytest.skip("no git history")
    subprocess.run(["tar", "-x", "-C", str(head)], input=arc.stdout, check=True)
    script = tmp_path / "dump.py"
    script.write_text(HEAD_DUMP)
    old = subprocess.run([sys.executable, "-I", str(script), str(head)], capture_output=True, text=True, check=True).stdout
    new = subprocess.run([sys.executable, "-I", str(script), root], capture_output=True, text=True, check=True).stdout
    old, new = ({t["name"]: t for t in json.loads(x)} for x in (old, new))
    assert len(old) > 300 and old == {n: new[n] for n in old}  # the reads served before are unchanged


# ---- restricted reads

RQ = [o for o in OPS if o["cls"] == "restricted_read" and o["path"].endswith(("/query", "/query/count"))]


@pytest.mark.parametrize("body", [
    {"Filter": [{"op": "gt", "field": "COST", "value": 1}]},
    {"Filter": [{"op": "gt", "field": " cost", "value": 1}]},
    {"Filter": [{"op": "gt", "field": ["cost"], "value": 1}]},
    {"Filter": [{"Op": "gt", "Field": "Rate", "Value": 1}]},
    {"filter": [{"op": "gt", "field": "userdefinedfields", "value": 1}]},
    {"Filter": [{"op": "gt", "field": "id", "value": 1, "UDF": True}]},
    {"Filter": [{"op": "and", "items": [{"op": "or", "items": [{"op": "eq", "field": "unitCost", "value": 1}]}]}]},
    {"Filter": [{"op": "gt", "field": "id", "value": 1}], "sort": "cost"},
    {"Filter": [{"op": "gt", "field": "id", "value": 1}], "OrderBy": "cost"},
    {"Filter": [{"op": "gt", "field": "id", "value": 1}], "IncludeFields": ["Cost"]},
    {"Filter": [{"op": "gt", "field": "id", "value": 1}], "includefields": ["userDefinedFields"]},
    {"Filter": [{"op": "gt", "field": "id", "value": 1}], "IncludeFields": "cost"},
    {"Filter": [{"op": "gt", "field": "id", "value": 1}], "IncludeFields": [["cost"]]},
])
async def test_restricted_query_refuses_tricks(body):
    for o in (BY["autotask_query_contracts"], BY["autotask_count_contracts"], BY["autotask_query_contract_service_units"], BY["autotask_query_time_entries"]):
        out, seen = await run(o["name"], httpx.Response(200, json={"queryCount": 1, "items": []}), {"body": body})
        if "error" in out:
            assert not seen
        else:  # a count drops everything but the (checked) Filter
            assert o["path"].endswith("/count") and set(json.loads(seen[0].content)) == {"Filter"}, (o["name"], body)


async def test_restricted_query_is_rebuilt_from_known_keys():
    row = {"items": [{"id": 1, "name": "n"}], "pageDetails": {}}
    out, seen = await run("autotask_query_contracts", httpx.Response(200, json=row),
                          {"body": {"filter": [{"OP": "GTE", "FIELD": "ID", "value": 0}], "maxrecords": 9999}})
    sent = json.loads(seen[0].content)
    assert set(sent) == {"Filter", "MaxRecords"} and sent["MaxRecords"] == generated.MAX_ITEMS


async def test_secrets_and_withheld_never_returned():
    item = {"id": 1, "name": "hook", "secretKey": "S1", "SecretKey": "S2", "webhookUrl": "https://h/S3", "WebhookURL": "S4",
            "deactivationUrl": "https://h/S5", "password": "S6", "nested": {"token": "S7", "list": [{"apiKey": "S8", "ok": 1}]},
            "userDefinedFields": [{"name": "x", "value": "S9"}], "cost": 1, "rate": 2, "homePhone": "S10",
            "pairs": [{"name": "Secret Key", "value": "S11"}, {"name": "Password", "value": "S12"}]}
    for name, args in (("autotask_get_ticket_webhooks", {"id": 1}), ("autotask_query_ticket_webhooks", {"body": {"Filter": [{"op": "gte", "field": "id", "value": 0}]}}),
                       ("autotask_list_ticket_webhook_fields_child", {"parent_id": 1})):
        data = {"items": [item], "pageDetails": {}} if name != "autotask_get_ticket_webhooks" else {"item": item}
        _, seen = None, []
        text = await build(name, httpx.Response(200, json=data), seen)(**args)
        own = ("S1", "S2") if name in generated.SECRET_TOOLS else ()  # the tool that returns the secret key, by design
        for s in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12"):
            assert (s in text) == (s in own), (name, s)
        assert '"ok":1' in text


async def test_attachment_data_omitted_in_every_shape():
    big = "QUJD" * 500
    for name, args, data in (
        ("autotask_get_ticket_attachments", {"id": 1}, {"item": {"id": 1, "Data": big}}),
        ("autotask_list_ticket_attachments_child", {"parent_id": 1}, {"items": [{"id": 1, "data": big}], "pageDetails": {}}),
        ("autotask_query_ticket_attachments", {"body": {"Filter": [{"op": "gte", "field": "id", "value": 0}]}}, {"items": [{"id": 1, "data": big}], "pageDetails": {}}),
    ):
        _, seen = None, []
        text = await build(name, httpx.Response(200, json=data), seen)(**args)
        assert "QUJD" not in text and "omitted" in text, name


async def test_query_page_text_and_continuation():
    rows = [{"id": i, "title": "t" * 200} for i in range(1, 51)]
    out, _ = await run("autotask_query_contracts", httpx.Response(200, json={"items": rows, "pageDetails": {"nextPageUrl": "x"}}),
                       {"body": {"Filter": [{"op": "gte", "field": "id", "value": 0}]}})
    assert out["page"]["returned"] < 50 or "next" in out["page"]
    assert "next" in out["page"] and '"gt"' in out["page"]["next"] and str(out["contracts" if "contracts" in out else "items"][-1]["id"]) in out["page"]["next"]


@pytest.mark.parametrize("field", ["payload", "errorMessage", "PAYLOAD"])
async def test_webhook_error_log_free_text_withheld(field):
    row = {"id": 1, "payload": "P1", "errorMessage": "E1", "sequenceNumber": 3}
    for name, args in (("autotask_get_webhook_event_error_logs", {"id": 1}),
                       ("autotask_query_webhook_event_error_logs", {"body": {"Filter": [{"op": "gte", "field": "id", "value": 0}]}})):
        data = {"item": row} if name.startswith("autotask_get") else {"items": [row], "pageDetails": {}}
        text = await build(name, httpx.Response(200, json=data), [])(**args)
        assert "P1" not in text and "E1" not in text and "sequenceNumber" in text
    for body in ({"Filter": [{"op": "contains", "field": field, "value": "x"}]},
                 {"Filter": [{"op": "gte", "field": "id", "value": 0}], "IncludeFields": [field]}):
        for n in ("autotask_query_webhook_event_error_logs", "autotask_count_webhook_event_error_logs"):
            out, seen = await run(n, httpx.Response(200, json={"queryCount": 1, "items": []}), {"body": body})
            if "error" in out:
                assert not seen
            else:
                assert field.lower() not in json.dumps(json.loads(seen[0].content)).lower()
