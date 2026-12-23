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
