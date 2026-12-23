"""What the review of the generated reads decided: how many are served, which response values never leave, what is marked untested."""
import json
import re

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from autotask_mcp.api import ApiError
from autotask_mcp.config import Settings, get_settings
from autotask_mcp.credentials import Credentials
from autotask_mcp.server import create_mcp
from autotask_mcp.tools.generated_client import GenClient
from autotask_mcp.tools import explicit, generated
from autotask_mcp.tools.generated_ops import DROP_FIELDS, EXCLUDED, FIELDS, OPS
from autotask_mcp.tools.generated_rows import MAX_ROWS, checked_query, shape

READS = [op for op in OPS if op["cls"] == "read"]
READ_NAMES = {op["name"] for op in READS}


def test_number_of_served_reads():
    assert len(READS) == 362


def test_secret_keys_never_leave_at_any_depth():
    for key in ("password", "new_client_secret", "api_key", "apiKey", "Refresh_Token", "clientSecret", "agent_integration_credentials"):
        out = generated.render({"rows": [{"id": 1, key: "SECRET", "in": {key: {"x": "SECRET"}}}], key: "SECRET"})
        assert json.loads(out) == {"rows": [{"id": 1}]}, key


def test_custom_field_named_like_a_secret_loses_its_value():
    fields = [{"name": "Admin Password", "value": "SECRET"}, {"label": "API key", "display": "SECRET"}, {"name": "Location", "value": "HQ"}]
    assert json.loads(generated.render({"customfields": fields})) == {
        "customfields": [{"name": "Admin Password"}, {"label": "API key"}, {"name": "Location", "value": "HQ"}]
    }


def test_untested_tools_say_so(monkeypatch):
    def marked(value):
        monkeypatch.setattr(generated, "UNTESTED", value)
        mcp = FastMCP("t")
        generated.register(mcp, lambda: None, check_grant=explicit.opened)
        tools = mcp._tool_manager.list_tools()
        assert len(tools) == len([o for o in OPS if o["name"] not in EXCLUDED])
        return {t.name for t in tools if "not yet tested with a live account" in t.description and t.name in READ_NAMES}

    names = {op["name"] for op in READS}
    one = READS[0]["name"]
    assert marked(True) == names
    assert marked({one}) == {one}
    assert marked(False) == set()


# ---- nothing withheld can be read, filtered on or worked out

BY = {op["name"]: op for op in OPS}
SERVED_ENTITIES = sorted({op["path"].split("/")[3] for op in READS if op["path"].endswith(("/query", "/query/count"))})
ID = {"op": "gte", "field": "id", "value": 0}
CREDS = Credentials("u@example.com", "s", "code", "https://webservices5.autotask.net")


def query(entity, *conditions, **more):
    return checked_query(f"/ATServicesRest/v1.0/{entity}/query", {"Filter": list(conditions), **more})


def test_an_entity_is_counted_only_if_it_can_be_read():
    readable = {op["path"].split("/")[3] for op in READS if op["path"].endswith("/query")}
    assert {op["path"].split("/")[3] for op in READS if op["path"].endswith("/query/count")} <= readable


def test_site_configurations_are_not_served():
    assert not [op["name"] for op in READS if "SiteConfigurations" in op["path"]]


def test_every_cost_rate_and_tax_field_of_a_served_entity_is_withheld():
    known = {"priceCostMethod", "exchangeRate", "isTaxExempt", "taxRegionID", "overrideCompanyTaxSettings", "quoteItemDefaultTaxCategoryId"}
    held = {f.lower() for f in DROP_FIELDS}
    left = {
        f"{e}.{f}" for e in SERVED_ENTITIES for f in FIELDS[e].split()
        if re.search(r"cost|rate|hourly|margin|markup|budget|revenue|tax|^notes$", f, re.I)
        and not re.search(r"corporate|separate|generate|operat|integrat", f, re.I) and f not in known and f.lower() not in held
    }
    assert left == set()


def test_withheld_fields_and_custom_fields_are_not_returned():
    row = {"id": 1, "name": "x", **{f: "HELD" for f in DROP_FIELDS}}
    row["userDefinedFields"] = [{"name": "WiFi PSK", "value": "HELD"}]
    assert json.loads(generated.render({"item": row})) == {"item": {"id": 1, "name": "x"}}
    out = shape(BY["autotask_query_configuration_items"], {"body": {}}, {"items": [row], "pageDetails": {"nextPageUrl": None}})
    assert json.loads(out) == {"items": [{"id": 1, "name": "x"}], "page": {"returned": 1}}


@pytest.mark.parametrize("entity", SERVED_ENTITIES)
def test_a_withheld_field_cannot_be_filtered_on_or_asked_for(entity):
    held = {f.lower() for f in DROP_FIELDS}
    for name in [f for f in FIELDS[entity].split() if f.lower() in held] + ["WiFi PSK", "userDefinedFields", "id ", "", None, "id.x"]:
        for spelled in {name, name.upper()} if name else {name}:
            cond = {"op": "gt", "field": spelled, "value": 1}
            for bad in (cond, {"op": "or", "items": [ID, cond]}, {"op": "and", "items": [{"op": "or", "items": [ID, cond]}]}):
                with pytest.raises(ApiError):
                    query(entity, ID, bad)
                with pytest.raises(ApiError):
                    checked_query(f"/ATServicesRest/v1.0/{entity}/query/count", {"Filter": [bad]})
            with pytest.raises(ApiError):
                query(entity, ID, IncludeFields=["id", spelled])


@pytest.mark.parametrize("body", [
    None, [], "x", {}, {"Filter": []}, {"Filter": "id>0"}, {"Filter": [ID], "filter": [{"op": "gt", "field": "hourlyCost", "value": 1}]},
    {"Filter": [ID], "search": "x"}, {"Filter": [{**ID, "Field": "hourlyCost"}]}, {"Filter": [{**ID, "udf": True}]}, {"Filter": [{**ID, "UDF": "true"}]},
    {"Filter": [{**ID, "items": [ID]}]}, {"Filter": [{"op": "gt", "items": [ID]}]}, {"Filter": [ID], "MaxRecords": 0}, {"Filter": [ID], "MaxRecords": "9"},
    {"Filter": [ID], "MaxRecords": True}, {"Filter": [ID], "IncludeFields": "id"},
])
def test_a_body_that_is_not_understood_is_refused(body):
    with pytest.raises(ApiError):
        checked_query("/ATServicesRest/v1.0/ConfigurationItems/query", body)


def test_an_entity_without_a_field_list_cannot_be_queried():
    with pytest.raises(ApiError):
        query("SomethingNew", ID)


def test_a_good_query_is_sent_as_asked():
    group = {"op": "or", "items": [{"op": "eq", "field": "isActive", "value": True}, {"op": "contains", "field": "referenceTitle", "value": "srv"}]}
    assert query("ConfigurationItems", ID, group) == {"Filter": [ID, group], "MaxRecords": MAX_ROWS}
    assert query("configurationitems", ID, maxrecords=500, includefields=["referenceTitle"]) == {
        "Filter": [ID], "MaxRecords": MAX_ROWS, "IncludeFields": ["id", "referenceTitle"]}
    assert checked_query("/x/Tickets/query/count", {"filter": ID}) == {"Filter": [ID]}


async def test_a_refused_query_never_reaches_autotask():
    def upstream(_):
        raise AssertionError("must not be called")

    mcp = FastMCP("t")
    generated.register(mcp, lambda: GenClient(CREDS, Settings(), httpx.MockTransport(upstream)), check_grant=lambda n: True, shape=shape)
    out = await mcp.call_tool("autotask_count_configuration_items", {"body": {"Filter": [{"op": "gt", "field": "hourlyCost", "value": 1}]}})
    error = json.loads((out[0] if isinstance(out, tuple) else out)[0].text)["error"]
    assert error["code"] == "invalid_argument" and "withheld" in error["message"] and error["retryable"] is False


# ---- a cut answer says how to go on

def pages(name, total, row, step):
    """Follow the note of each page until there is none, and return every id seen."""
    op, seen, calls, kw = BY[name], [], 0, step(None)
    everything = [row(i) for i in range(1, total + 1)]
    while calls < 100:
        calls += 1
        if op["path"].endswith("/query"):
            after = max([c["value"] for c in kw["body"]["Filter"] if c["op"] == "gt"], default=0)
            rest = [r for r in everything if r["id"] > after]
            size = checked_query(op["path"], kw["body"])["MaxRecords"]
            data = {"items": rest[:size], "pageDetails": {"count": size, "nextPageUrl": "https://x" if len(rest) > size else None}}
        else:
            data = {"items": everything, "pageDetails": {"nextPageUrl": None}}
        text = shape(op, kw, data)
        assert len(text) <= generated.MAX_CHARS
        out = json.loads(text)
        seen += [r["id"] for r in out["items"]]
        if "next" not in out["page"]:
            return seen, calls
        kw = step(out["page"]["next"])
    raise AssertionError("paging does not end")


@pytest.mark.parametrize("size", [None, 7, 500])
@pytest.mark.parametrize("text", ["x", "y" * 3000])
def test_every_record_of_a_query_can_be_reached(size, text):
    def step(note):
        body = {"Filter": [ID] if note is None else [ID, json.loads(re.search(r"\{.*\}", note).group())]}
        return {"body": {**body, "MaxRecords": size} if size else body}

    seen, calls = pages("autotask_query_tickets", 120, lambda i: {"id": i, "title": "t", "description": text, "resolution": text}, step)
    assert seen == list(range(1, 121)) and calls > 1


@pytest.mark.parametrize("name", ["autotask_list_company_locations_child"])
def test_every_record_of_a_list_can_be_reached(name):
    def step(note):
        return {"limit": 30, "offset": int(re.search(r"offset=(\d+)", note).group(1)) if note else None}

    seen, calls = pages(name, 100, lambda i: {"id": i, "name": "n" * 400}, step)
    assert seen == list(range(1, 101)) and calls >= 4


def test_list_entities_gives_every_entity_in_a_few_calls():
    rows = [{"name": f"Entity{i}", "canQuery": True, "canCreate": False} for i in range(231)]
    out = json.loads(shape(BY["autotask_list_entities"], {"limit": 500}, {"entityDescriptions": rows}))
    assert len(out["entityDescriptions"]) == 231 and out["page"] == {"returned": 231, "total": 231}


def test_a_list_autotask_itself_cuts_says_so():
    data = {"items": [{"id": 1}], "pageDetails": {"nextPageUrl": "https://x"}}
    page = json.loads(shape(BY["autotask_list_company_locations_child"], {}, data))["page"]
    assert page["total"] == "more than 1" and "query tool" in page["next"]


def test_a_record_too_long_for_one_answer_does_not_stop_the_paging():
    long = {"id": 5, **{f"f{i}": "z" * 600 for i in range(60)}}
    out = json.loads(shape(BY["autotask_query_tickets"], {"body": {}}, {"items": [long, {"id": 6}], "pageDetails": {}}))
    assert [r["id"] for r in out["items"]] == [5, 6] and "IncludeFields" in out["items"][0]["_too_long"]


# ---- a tool that is switched off looks like one that does not exist

async def test_execute_tool_does_not_tell_a_closed_tool_from_a_missing_one(monkeypatch):
    mcp = create_mcp(get_settings(), check_grant=explicit.opened)

    async def answer(name):
        out = await mcp.call_tool("autotask_execute_tool", {"toolName": name, "arguments": {"id": 1}})
        return (out[0] if isinstance(out, tuple) else out)[0].text

    closed, missing = await answer("autotask_get_tickets"), await answer("autotask_no_such_tool")
    assert "Unknown tool" in closed and closed.replace("autotask_get_tickets", "autotask_no_such_tool") == missing
