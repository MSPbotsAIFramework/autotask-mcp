# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""A ticket created with extra steps keeps its id when a later write fails, and says how to finish."""

import httpx
import pytest
import respx
from conftest import ZONE

pytestmark = pytest.mark.usefixtures("creds")

KINDS = {"429": "not_run", "500": "unknown", "timeout": "unknown"}


def respond(kind):
    def side_effect(request):
        if kind == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(int(kind))

    return side_effect


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    from autotask_mcp import api

    async def fast(_):
        return None

    monkeypatch.setattr(api.asyncio, "sleep", fast)


@pytest.mark.parametrize("kind", KINDS)
@respx.mock
async def test_create_ticket_keeps_the_id_when_an_additional_contact_fails(call, kind):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 77}))
    extra = respx.post(f"{ZONE}/TicketAdditionalContacts").mock(
        side_effect=[httpx.Response(200, json={"itemId": 1}), respond(kind)]
    )
    out = await call(
        "autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12, 13]
    )
    assert extra.call_count == 2
    assert out["id"] == 77 and out["created"] is True
    ok, bad = out["additionalContacts"]
    assert ok == {"contactID": 12, "added": True}
    assert bad["added"] is False and bad["state"] == KINDS[kind] and bad["retryable"] is (kind == "429")
    assert "Ticket 77 was created" in out["warning"] and "autotask_raw_request" in out["warning"]
    assert "Do not create the ticket again" in out["warning"]
    if kind == "429":
        assert "did not run" in out["warning"]
    else:
        assert "check" in out["warning"]


@respx.mock
async def test_create_ticket_refused_contact_gives_the_reason(call):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 77}))
    respx.post(f"{ZONE}/TicketAdditionalContacts").mock(
        return_value=httpx.Response(400, json={"errors": ["contact is not valid"]})
    )
    out = await call("autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12])
    assert out["id"] == 77 and out["additionalContacts"][0]["state"] == "refused"
    assert "contact is not valid" in out["warning"]


@respx.mock
async def test_create_ticket_without_failures_has_no_warning(call):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 77}))
    respx.post(f"{ZONE}/TicketAdditionalContacts").mock(return_value=httpx.Response(200, json={"itemId": 1}))
    respx.get(f"{ZONE}/Tickets/77").mock(
        return_value=httpx.Response(200, json={"item": {"id": 77, "ticketNumber": "T20260101.0001"}})
    )
    out = await call("autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12])
    assert "warning" not in out and out["additionalContacts"] == [{"contactID": 12, "added": True}]


@pytest.mark.parametrize("kind", KINDS)
@respx.mock
async def test_assign_least_loaded_reports_a_failed_contact_after_creating(call, kind):
    respx.post(f"{ZONE}/Tickets/query/count").mock(return_value=httpx.Response(200, json={"queryCount": 1}))
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 88}))
    respx.post(f"{ZONE}/TicketAdditionalContacts").mock(side_effect=respond(kind))
    out = await call(
        "autotask_assign_least_loaded_resource",
        technicians=[{"resourceID": 4, "roleID": 30}],
        status=1,
        queueIDs=[5],
        createTicket={"companyID": 1, "title": "t", "description": "d", "ticketAdditionalContacts": [12]},
    )
    assert out["ticketID"] == 88 and out["created"] is True
    assert out["additionalContacts"][0]["state"] == KINDS[kind]
    assert "Ticket 88 was created" in out["warning"]


@pytest.mark.parametrize("kind", ["429", "500"])
@respx.mock
async def test_remaining_contacts_are_not_sent_after_429_or_unknown(call, kind):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 77}))
    extra = respx.post(f"{ZONE}/TicketAdditionalContacts").mock(side_effect=respond(kind))
    out = await call(
        "autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12, 13, 14]
    )
    assert extra.call_count == 1
    rows = out["additionalContacts"]
    assert [r["contactID"] for r in rows] == [12, 13, 14]
    assert all(r["state"] == "not_run" and r["added"] is False for r in rows[1:])
    assert "was not sent" in out["warning"]


@respx.mock
async def test_refused_contact_does_not_stop_the_rest(call):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 77}))
    extra = respx.post(f"{ZONE}/TicketAdditionalContacts").mock(
        side_effect=[httpx.Response(400, json={"errors": ["bad"]}), httpx.Response(200, json={"itemId": 1})]
    )
    out = await call(
        "autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12, 13]
    )
    assert extra.call_count == 2 and out["additionalContacts"][1]["added"] is True


@respx.mock
async def test_ticket_post_without_id_reports_unknown_outcome(call):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={}))
    extra = respx.post(f"{ZONE}/TicketAdditionalContacts").mock(return_value=httpx.Response(200, json={"itemId": 1}))
    out = await call("autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12])
    assert extra.call_count == 0
    assert out["id"] is None and out["created"] is None
    assert "outcome is unknown" in out["warning"] and "Check for it before retrying" in out["warning"]
    assert "NOT added" in out["warning"]


@respx.mock
async def test_warning_names_the_fallback_route_and_the_check(call):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 77}))
    respx.post(f"{ZONE}/TicketAdditionalContacts").mock(return_value=httpx.Response(500))
    out = await call("autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12])
    assert "404/405" in out["warning"] and "/Tickets/77/AdditionalContacts" in out["warning"]
    assert "autotask_raw_request GET /Tickets/77/AdditionalContacts" in out["warning"]


@pytest.mark.parametrize("answer", [httpx.Response(200, json={}), httpx.Response(204)])
@pytest.mark.parametrize("extra", [[], [12]])
@respx.mock
async def test_idless_ticket_post_is_unknown_with_or_without_contacts(call, answer, extra):
    respx.post(f"{ZONE}/Tickets").mock(return_value=answer)
    contacts = respx.post(f"{ZONE}/TicketAdditionalContacts").mock(return_value=httpx.Response(200, json={"itemId": 1}))
    out = await call(
        "autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=extra
    )
    assert contacts.call_count == 0
    assert out["id"] is None and out["created"] is None
    assert "outcome is unknown" in out["warning"] and "Check for it before retrying" in out["warning"]
    assert ("NOT added" in out["warning"]) is bool(extra)


@pytest.mark.parametrize("answer", [httpx.Response(200, json={}), httpx.Response(204)])
@pytest.mark.parametrize("extra", [[], [12]])
@respx.mock
async def test_assign_least_loaded_idless_ticket_post_is_not_created(call, answer, extra):
    respx.post(f"{ZONE}/Tickets/query/count").mock(return_value=httpx.Response(200, json={"queryCount": 1}))
    respx.post(f"{ZONE}/Tickets").mock(return_value=answer)
    respx.post(f"{ZONE}/TicketAdditionalContacts").mock(return_value=httpx.Response(200, json={"itemId": 1}))
    out = await call(
        "autotask_assign_least_loaded_resource",
        technicians=[{"resourceID": 4, "roleID": 30}],
        status=1,
        queueIDs=[5],
        createTicket={"companyID": 1, "title": "t", "description": "d", "ticketAdditionalContacts": extra},
    )
    assert out["ticketID"] is None and out["created"] is None
    assert "outcome is unknown" in out["warning"]


@pytest.mark.parametrize("answer", [httpx.Response(200, json={}), httpx.Response(204)])
@respx.mock
async def test_idless_contact_answer_is_unknown_and_stops_the_rest(call, answer):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 77}))
    extra = respx.post(f"{ZONE}/TicketAdditionalContacts").mock(return_value=answer)
    out = await call(
        "autotask_create_ticket", companyID=1, title="t", description="d", ticketAdditionalContacts=[12, 13]
    )
    assert extra.call_count == 1
    first, second = out["additionalContacts"]
    assert first["added"] is False and first["state"] == "unknown"
    assert second["added"] is False and second["state"] == "not_run"
    assert out["id"] == 77 and out["created"] is True
    assert "check" in out["warning"] and "Do not create the ticket again" in out["warning"]
