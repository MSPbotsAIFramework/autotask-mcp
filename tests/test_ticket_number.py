# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""autotask_create_ticket returns the ticket number, and a failed read-back never looks like a failed create."""

import asyncio

import httpx
import pytest
import respx
from conftest import ZONE

from autotask_mcp.tools import tickets

pytestmark = pytest.mark.usefixtures("creds")

ARGS = {"companyID": 1, "title": "t", "description": "d"}


def mock_create():
    return respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={"itemId": 99}))


def assert_created_without_number(out, create):
    assert create.call_count == 1  # the write is never sent again
    assert "error" not in out
    assert out["id"] == 99 and out["created"] is True and out["ticketNumber"] is None
    assert "Ticket 99 was created" in out["warning"] and "Do not create the ticket again" in out["warning"]


@respx.mock
async def test_returns_the_ticket_number(call):
    create = mock_create()
    read = respx.get(f"{ZONE}/Tickets/99").mock(
        return_value=httpx.Response(200, json={"item": {"id": 99, "ticketNumber": "T20260101.0001"}})
    )
    out = await call("autotask_create_ticket", **ARGS)
    assert out == {"id": 99, "created": True, "entity": "Tickets", "ticketNumber": "T20260101.0001"}
    assert create.call_count == 1 and read.call_count == 1


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(401),
        httpx.Response(403, json={"errors": ["no read permission"]}),
        httpx.Response(404, json={"errors": ["not found"]}),
        httpx.Response(500, json={"errors": ["boom"]}),
        httpx.Response(200, json={"item": None}),
        httpx.Response(200, json={"item": {"id": 99}}),
        httpx.Response(200, json=["unexpected"]),
        httpx.Response(200, text="not json"),
    ],
)
@respx.mock
async def test_failed_read_back_still_reports_the_ticket(call, answer):
    create = mock_create()
    respx.get(f"{ZONE}/Tickets/99").mock(return_value=answer)
    assert_created_without_number(await call("autotask_create_ticket", **ARGS), create)


@pytest.mark.parametrize("answer", [httpx.Response(429, headers={"Retry-After": "20"}), httpx.ReadTimeout("slow")])
@respx.mock
async def test_read_back_retries_stay_inside_the_time_cap(call, answer, monkeypatch):
    monkeypatch.setattr(tickets, "TICKET_NUMBER_TIMEOUT", 0.05)
    create = mock_create()
    route = respx.get(f"{ZONE}/Tickets/99")
    route.mock(side_effect=answer) if isinstance(answer, Exception) else route.mock(return_value=answer)
    assert_created_without_number(await asyncio.wait_for(call("autotask_create_ticket", **ARGS), 5), create)


@respx.mock
async def test_hanging_read_back_is_cut_off(call, monkeypatch):
    monkeypatch.setattr(tickets, "TICKET_NUMBER_TIMEOUT", 0.05)
    create = mock_create()

    async def hang(request):
        await asyncio.Event().wait()

    respx.get(f"{ZONE}/Tickets/99").mock(side_effect=hang)
    assert_created_without_number(await asyncio.wait_for(call("autotask_create_ticket", **ARGS), 5), create)


@respx.mock
async def test_contact_warning_is_kept(call):
    create = mock_create()
    respx.post(f"{ZONE}/TicketAdditionalContacts").mock(return_value=httpx.Response(400, json={"errors": ["bad"]}))
    respx.get(f"{ZONE}/Tickets/99").mock(return_value=httpx.Response(403))
    out = await call("autotask_create_ticket", **ARGS, ticketAdditionalContacts=[12])
    assert_created_without_number(out, create)
    assert "contact 12" in out["warning"] and "could not be read back" in out["warning"]


@respx.mock
async def test_no_read_back_without_a_ticket_id(call):
    respx.post(f"{ZONE}/Tickets").mock(return_value=httpx.Response(200, json={}))
    out = await call("autotask_create_ticket", **ARGS)
    assert out["id"] is None and out["created"] is None and out["ticketNumber"] is None
    assert "outcome is unknown" in out["warning"] and "was created" not in out["warning"]
