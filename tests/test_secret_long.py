"""A secret tool returns its secret whole (no 600-char or 24000-char cut); nothing else does, and no log or error carries it."""
import base64
import json
import logging

import httpx
import pytest

from autotask_mcp.tools import generated
from autotask_mcp.tools.generated_ops import OPS
from test_secret_tools import BY, SECRET, build, payload

LONG = "S3cr3t-" + "x7Q" * 500  # 1507 characters
KIND_FIELD = {"authToken": "autotask_authenticate_api_user", "password": "autotask_get_client_portal_users",
              "secret": "autotask_get_integration_vendor_widgets", "secretKey": "autotask_get_ticket_webhooks"}


def row(field):
    return {"id": 1, "name": "n", field: LONG, "other": "o" * 2000}


def reply(op, field, n=1):
    if op["path"].endswith("/query"):
        return {"items": [row(field) for _ in range(n)], "pageDetails": {}}
    return {"item": row(field)} if "{id}" in op["path"] else row(field)


def args(op):
    out = {p["py"]: (7 if p["type"] == "integer" else "7") for p in op["params"] if p["req"]}
    if op["body"]:
        out["body"] = {"Filter": [{"op": "gte", "field": "id", "value": 0}]}
    return out


def test_every_secret_tool_kind_is_covered():
    assert set(KIND_FIELD) == {f for v in generated.SECRET_TOOLS.values() for f in (x for x in KIND_FIELD if x.lower() in v)}


@pytest.mark.parametrize("name", SECRET)
async def test_the_secret_is_returned_whole(name):
    op = BY[name]
    field = next(f for f in KIND_FIELD if f.lower() in generated.SECRET_TOOLS[name])
    text = await build(op, httpx.Response(200, json=reply(op, field)), [])(**args(op))
    assert LONG in text
    assert "o" * 2000 not in text  # other long strings are still cut


@pytest.mark.parametrize("name", [n for n in SECRET if n.startswith("autotask_query_")])
async def test_a_page_of_long_secrets_is_not_cut_at_the_size_limit(name):
    op = BY[name]
    field = next(f for f in KIND_FIELD if f.lower() in generated.SECRET_TOOLS[name])
    text = await build(op, httpx.Response(200, json=reply(op, field, 30)), [])(**args(op))
    assert len(text) > generated.MAX_CHARS
    out = json.loads(text)
    assert "truncated" not in out
    assert text.count(LONG) == 30


@pytest.mark.parametrize("name", SECRET)
async def test_the_secret_is_not_in_errors_or_logs(name, caplog):
    op = BY[name]
    field = next(f for f in KIND_FIELD if f.lower() in generated.SECRET_TOOLS[name])
    for status in (400, 401, 404, 429, 500):
        with caplog.at_level(logging.DEBUG):
            text = await build(op, httpx.Response(status, json={"message": "no", "item": row(field)}), [])(**args(op))
        assert LONG not in text, (name, status)
    assert LONG not in caplog.text


async def test_no_other_tool_returns_it():
    plain = [o for o in OPS if o["name"] not in generated.SECRET_TOOLS and o["cls"] in ("read", "restricted_read") and o["method"] in ("GET", "POST")]
    for op in plain[::11]:
        for field in KIND_FIELD:
            text = await build(op, httpx.Response(200, json=reply(op, field)), [])(**args(op))
            assert LONG not in text and "S3cr3t" not in text, (op["name"], field)
    for field in KIND_FIELD:
        assert "S3cr3t" not in generated.render({"items": [row(field)]})


async def test_the_secret_stays_whole_inside_nested_values():
    op = BY["autotask_get_ticket_webhooks"]
    data = {"item": {"id": 1, "secretKey": LONG, "extra": {"secretKey": LONG, "note": "z" * 900}}}
    text = await build(op, httpx.Response(200, json=data), [])(**args(op))
    assert text.count(LONG) == 2 and "z" * 900 not in text


PDF = BY["autotask_get_invoice_pdf"]
RAW = bytes(range(256)) * 20


async def test_invoice_pdf_base64_string_is_withheld():
    data = {"data": base64.b64encode(RAW).decode(), "fileName": "inv.pdf"}
    text = await build(PDF, httpx.Response(200, json=data), [])(id=3)
    assert "omitted" in text and "inv.pdf" in text and data["data"][:40] not in text


async def test_invoice_pdf_byte_array_is_withheld():
    data = {"data": list(RAW), "fileName": "inv.pdf"}
    text = await build(PDF, httpx.Response(200, json=data), [])(id=3)
    out = json.loads(text)
    assert out["fileName"] == "inv.pdf" and "omitted" in out["data"] and "bytes" in out["data"] and "5120" in out["data"]


async def test_invoice_pdf_short_content_either_way_is_not_a_cut_copy():
    small = await build(PDF, httpx.Response(200, json={"data": [1, 2, 3], "fileName": "a"}), [])(id=3)
    assert json.loads(small)["data"] == [1, 2, 3]
    b64 = await build(PDF, httpx.Response(200, json={"data": "QUJD", "fileName": "a"}), [])(id=3)
    assert json.loads(b64)["data"] == "QUJD"
