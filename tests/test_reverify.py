"""Independent re-check: webhook error-log fields stay withheld, served reads unchanged, change tools gated and sent once."""
import itertools
import json

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from autotask_mcp.api import ApiError
from autotask_mcp.config import Settings
from autotask_mcp.credentials import Credentials
from autotask_mcp.tools import explicit, generated
from autotask_mcp.tools.generated_client import GenClient, redact
from autotask_mcp.tools.generated_ops import DROP_FIELDS, EXCLUDED, FIELDS, OPS
from autotask_mcp.tools.generated_rows import checked_query, shape

CREDS = Credentials("u@example.com", "s", "code", "https://webservices5.autotask.net")
ENTITY = "WebhookEventErrorLogs"
HIDDEN = ("payload", "errorMessage")
# names added to DROP_FIELDS after c79c1c9
NEW_DROPS = {n.lower() for n in (
    "averageCost contractHourlyRate cost dailyProratedCost estimatedCost extendedCost highestCost internalCost "
    "internalCurrencyContractHourlyRate internalCurrencyOverageBillingRate internalCurrencyRate internalCurrencyUnitCost onetimeCost "
    "ourCost overageBillingRate perTicketRate periodCost quarterlyCost rate rateCostExpression semiannualCost totalCost vendorCost "
    "yearlyCost homePhone payrollIdentifier payrollType accountingReferenceID webhookUrl deactivationUrl payload errorMessage").split()}


def spellings(name):
    return {name, name.lower(), name.upper(), name.capitalize(), name[0].upper() + name[1:], name.swapcase()}


def entity_of(path):
    parts = path.rstrip("/").split("/")
    return parts[-3] if parts[-1].lower() == "count" else parts[-2]


QUERY_PATHS = [(op, entity_of(op["path"])) for op in OPS if op["path"].endswith(("/query", "/query/count"))]


def conds(field):
    c = {"op": "eq", "field": field, "value": "x"}
    return [
        [c],
        [{"op": "and", "items": [c]}],
        [{"op": "or", "items": [{"op": "and", "items": [{"op": "eq", "field": "id", "value": 1}, {"op": "or", "items": [c]}]}]}],
        {"op": "eq", "field": field, "value": "x"},
    ]


def refused(path, body):
    with pytest.raises(ApiError) as e:
        checked_query(path, body)
    assert e.value.code == "invalid_argument"


@pytest.mark.parametrize("name", HIDDEN)
def test_hidden_fields_are_in_the_drop_set_and_not_allowed_anywhere(name):
    assert name.lower() in {d.lower() for d in DROP_FIELDS}
    for entity, names in FIELDS.items():
        if name.lower() in names.lower().split():
            assert entity == ENTITY  # the only entity that has them


def test_every_query_and_count_tool_refuses_hidden_fields_in_every_case_and_nesting():
    n = 0
    for op, entity in QUERY_PATHS:
        for name in HIDDEN:
            for sp in spellings(name):
                for flt in conds(sp):
                    refused(op["path"], {"Filter": flt})
                    n += 1
                if op["path"].endswith("/query"):
                    refused(op["path"], {"Filter": conds("id")[0], "IncludeFields": ["id", sp]})
                    refused(op["path"], {"Filter": conds("id")[0], "IncludeFields": [sp]})
    assert n > 1000


def test_variants_that_try_to_smuggle_a_field():
    p = f"/ATServicesRest/v1.0/{ENTITY}/query"
    c = "/ATServicesRest/v1.0/WebhookEventErrorLogs/query/count"
    ok = [{"op": "gte", "field": "id", "value": 0}]
    for bad in (" payload", "payload ", "payload\x00", "pay​load", ["payload"], {"a": 1}, None, 5, "", "ＰＡＹＬＯＡＤ", "errorMessage\n"):
        refused(p, {"Filter": [{"op": "eq", "field": bad, "value": "x"}]})
        refused(c, {"Filter": [{"op": "eq", "field": bad, "value": "x"}]})
        refused(p, {"Filter": ok, "IncludeFields": [bad]})
    for extra in ({"OrderBy": "payload"}, {"orderby": [{"field": "errorMessage"}]}, {"Sort": "payload"}, {"Fields": "payload"},
                  {"IncludeFields": "payload"}, {"search": "payload"}, {"filter": ok, "Filter": ok}):
        refused(p, {"Filter": ok, **extra})
        if "IncludeFields" in extra:  # a count ignores it and never forwards it
            assert checked_query(c, {"Filter": ok, **extra}) == {"Filter": ok}
        else:
            refused(c, {"Filter": ok, **extra})
    for udf in ({"op": "eq", "field": "id", "value": 1, "udf": True}, {"op": "eq", "udf": "payload", "field": "id"}):
        refused(p, {"Filter": [udf]})
    refused(p, {"Filter": [{"op": "and", "items": [{"op": "eq", "field": "payload", "value": 1}], "field": "id"}]})
    refused(p, {"Filter": [{"op": "eq", "field": "id", "value": 1, "extra": "payload"}]})
    refused(p, {"Filter": [{"items": [{"op": "eq", "field": "errorMessage", "value": "x"}]}]})
    deep = ok
    for _ in range(12):
        deep = [{"op": "and", "items": deep}]
    refused(p, {"Filter": deep})
    out = checked_query(p, {"Filter": ok, "IncludeFields": ["id", "createDateTime"]})
    assert out["IncludeFields"] == ["id", "createDateTime"]


def test_hidden_fields_are_dropped_from_any_response_in_any_case_and_depth():
    row = {"id": 1, "Payload": "{secret}", "ERRORMESSAGE": "boom", "ok": "keep",
           "nested": [{"payload": "x", "errorMessage": "y", "deep": {"PayLoad": "z", "fine": 1}}]}
    text = generated.render({"items": [row]})
    assert "secret" not in text and "boom" not in text and '"x"' not in text and "z" not in text.replace("fine", "")
    assert "keep" in text and "fine" in text
    op = next(o for o in OPS if o["name"] == "autotask_query_webhook_event_error_logs")
    out = shape(op, {"body": {"Filter": []}}, {"items": [row], "pageDetails": {}})
    assert "secret" not in out and "boom" not in out and "keep" in out


async def run_tool(name, handler, args, grant=True):
    op = next(o for o in OPS if o["name"] == name)
    seen = []

    def h(request):
        seen.append(request)
        return handler(request)

    fac = lambda: GenClient(CREDS, Settings(max_retries=2, call_budget_seconds=10), httpx.MockTransport(h))  # noqa: E731
    fn = generated._build_fn(op, fac, (lambda n: grant), None, shape)
    return json.loads(await fn(**args)), seen


async def test_restricted_error_log_tools_return_no_hidden_field_and_send_no_hidden_filter():
    body = {"items": [{"id": 1, "payload": "SECRETBODY", "errorMessage": "SECRETERR", "sequenceNumber": 3}]}
    out, seen = await run_tool("autotask_query_webhook_event_error_logs", lambda r: httpx.Response(200, json=body),
                               {"body": {"Filter": [{"op": "gte", "field": "id", "value": 0}], "IncludeFields": ["id", "sequenceNumber"]}})
    text = json.dumps(out)
    assert "SECRET" not in text and out["items"][0]["sequenceNumber"] == 3
    sent = json.loads(seen[0].content)
    assert sent["IncludeFields"] == ["id", "sequenceNumber"]
    out, seen = await run_tool("autotask_get_webhook_event_error_logs", lambda r: httpx.Response(200, json={"item": body["items"][0]}), {"id": 1})
    assert "SECRET" not in json.dumps(out) and out["item"]["id"] == 1
    out, seen = await run_tool("autotask_query_webhook_event_error_logs", lambda r: httpx.Response(200, json=body),
                               {"body": {"Filter": [{"op": "contains", "field": "ErrorMessage", "value": "x"}]}})
    assert out["error"]["code"] == "invalid_argument" and not seen
    out, seen = await run_tool("autotask_count_webhook_event_error_logs", lambda r: httpx.Response(200, json={"queryCount": 1}),
                               {"body": {"Filter": [{"op": "eq", "field": "PAYLOAD", "value": "x"}]}})
    assert out["error"]["code"] == "invalid_argument" and not seen


def test_error_log_tools_are_restricted_and_gated():
    names = {o["name"] for o in OPS if ENTITY in o["path"]}
    assert names and all(o["cls"] != "read" for o in OPS if o["name"] in names)
    mcp = FastMCP("t")
    generated.register(mcp, lambda: None, check_grant=explicit.opened)
    tools = {t.name: t for t in mcp._tool_manager.list_tools()}
    assert names <= set(tools) and all(tools[n].meta[explicit.MARK] is True for n in names)


def served_entities(op):
    """Entity whose records the op returns: the first path segment (query/get/count), or the parent (child ops return child records, named differently)."""
    parts = op["path"].split("/v1.0/")[-1].strip("/").split("/")
    return [parts[0]] if not any(p["wire"] == "parentId" for p in op["params"]) else []


def test_served_read_answers_cannot_have_changed_by_the_new_drop_names():
    """Served read ops: no built-in field of the entity is one of the names added to DROP_FIELDS."""
    reads = [o for o in OPS if o["cls"] == "read"]
    assert reads
    hit = {}
    for o in reads:
        for seg in served_entities(o):
            f = {x.lower() for x in FIELDS.get(seg, "").split()}
            if f & NEW_DROPS:
                hit[o["name"]] = sorted(f & NEW_DROPS)
    assert not hit, hit


def test_old_and_new_ops_and_drop_prefix():
    assert generated.SERVED == ("read", "restricted_read", "write", "high_risk")
    assert not EXCLUDED.keys() - {o["name"] for o in OPS}


def test_generic_slim_of_read_sample_changes_only_for_new_names():
    """A response made of every built-in field of every served-read entity is rendered the same as before (old drop set = new - NEW_DROPS)."""
    old = {d for d in generated.DROP_FIELDS} - NEW_DROPS
    for o in OPS:
        if o["cls"] != "read":
            continue
        for seg in served_entities(o):
            names = FIELDS.get(seg, "").split()
            if not names:
                continue
            row = {n: "v" for n in names}
            new_keys = set(generated.slim(row))
            old_keys = {n for n in names if n.lower() not in old and not generated.DROP_PATTERN.search(n.lower())}
            assert new_keys == old_keys, (o["name"], new_keys ^ old_keys)


# ---- gating and write-once on a sample of 30 change tools
SAMPLE_ALL = [o for o in OPS if o["cls"] in ("write", "high_risk") and o["name"] not in EXCLUDED]
SAMPLE = SAMPLE_ALL[:: max(1, len(SAMPLE_ALL) // 30)][:30]


def args_for(op):
    out = {}
    for p in op["params"]:
        if p["req"]:
            out[p["py"]] = 7 if p["type"] == "integer" else "7"
    if op["body"]:
        out["body"] = {"id": 7, "a": 1}
    return out


def test_sample_size():
    assert len(SAMPLE) == 30


@pytest.mark.parametrize("op", SAMPLE, ids=lambda o: o["name"])
async def test_gate_closed_sends_nothing_and_no_confirm(op):
    assert "confirm" not in {p["py"] for p in op["params"]}
    out, seen = await run_tool(op["name"], lambda r: httpx.Response(200, json={"itemId": 1}), args_for(op), grant=False)
    assert out["error"]["code"] == "unauthorized" and not seen


@pytest.mark.parametrize("op", SAMPLE, ids=lambda o: o["name"])
async def test_one_request_per_outcome(op):
    cases = {
        500: False, 502: False, 301: False, 307: False, 308: False, 429: True, 400: None,
    }
    for status, retry in cases.items():
        out, seen = await run_tool(op["name"], lambda r, s=status: httpx.Response(s, text="no", headers={"Location": "https://other.example/x", "Retry-After": "0"}), args_for(op))
        assert len(seen) == 1, (op["name"], status, len(seen))
        err = out["error"]
        if retry is not None:
            assert err["retryable"] is retry, (op["name"], status, err)
        if status in (500, 502, 301, 307, 308):
            assert "may already have been carried out" in err["message"] and err["retryable"] is False
        if status == 429:
            assert "retryable" in err
    for exc in (httpx.ReadTimeout, httpx.RemoteProtocolError, httpx.ConnectError):
        def boom(r, e=exc):
            raise e("x", request=r)
        out, seen = await run_tool(op["name"], boom, args_for(op))
        assert len(seen) == 1
        if exc is not httpx.ConnectError:
            assert out["error"]["retryable"] is False and "may already" in out["error"]["message"]
    out, seen = await run_tool(op["name"], lambda r: httpx.Response(200, content=b""), args_for(op))
    assert len(seen) == 1
