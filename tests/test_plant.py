"""15. Plant/Unit away from the official address: the plant_* fields, their card, and add_other_plant."""

import asyncio
import os

import pytest

from app.browser_portal import PortalDriver
from app.fields import FIELDS, PLANT_FIELDS, Refused, confirm_card, confirmed_values
from app.session import Fact, Session
from app.tools import TOOLS, ToolRunner, sections

UNIT = {"flat": "Gala 4", "village": "Ambarnath", "road": "MIDC Road", "city": "Ambarnath", "pin": "421506"}


def runner_for(session):
    sent = []

    async def send(event):
        sent.append(event)

    return ToolRunner(session, send, heard="Gala 4, MIDC Road, Ambarnath 421506"), sent


async def confirm_plant_card(runner, session):
    for part, value in UNIT.items():
        await runner.save_field(f"plant_{part}", value)
    await runner.read_back([f"plant_{part}" for part in UNIT])
    return await confirm_card(session, runner.send, fill=True, notes=[])


def test_plant_fields_are_saved_but_never_form_fields():
    assert set(PLANT_FIELDS).isdisjoint(FIELDS)
    schema = {tool["name"]: tool["parameters"]["properties"] for tool in TOOLS}
    assert set(PLANT_FIELDS) <= set(schema["save_field"]["name"]["enum"])
    assert "add_other_plant" in schema["portal_action"]["action"]["enum"]
    assert sections(["plant_flat", "plant_pin"]) == ["plant"]


def test_a_confirmed_plant_pin_fills_its_own_state_and_district_and_nothing_reaches_the_form():
    session = Session()
    session.facts["state"] = Fact("Karnataka", "confirmed")  # The office elsewhere: no clash with the plant PIN.
    runner, sent = runner_for(session)
    assert asyncio.run(confirm_plant_card(runner, session))
    assert session.facts["plant_state"] == Fact("Maharashtra", "confirmed")
    assert session.facts["plant_district"] == Fact("Thane", "confirmed")
    assert session.facts["state"] == Fact("Karnataka", "confirmed")
    assert not [event for event in sent if event["type"] == "portal_fill"]
    assert not any(name.startswith("plant_") for name, _ in confirmed_values(session))
    assert not session.filled & set(PLANT_FIELDS)
    with pytest.raises(Refused, match="add_other_plant"):
        asyncio.run(runner.fill_portal(["plant_city"]))


def test_add_other_plant_sends_only_the_confirmed_plant_address():
    session = Session()
    runner, sent = runner_for(session)
    with pytest.raises(Refused, match="business_name"):
        asyncio.run(runner.portal_action("add_other_plant"))
    session.filled.add("business_name")
    with pytest.raises(Refused, match="Save and confirm plant_flat"):
        asyncio.run(runner.portal_action("add_other_plant"))
    asyncio.run(runner.save_field("plant_flat", "Gala 4"))  # Pending: not enough.
    with pytest.raises(Refused, match="plant_flat"):
        asyncio.run(runner.portal_action("add_other_plant"))
    asyncio.run(confirm_plant_card(runner, session))
    sent.clear()
    result = asyncio.run(runner.portal_action("add_other_plant"))
    assert "Gala 4, Ambarnath, MIDC Road, Ambarnath, Thane, Maharashtra - 421506" in result
    assert sent == [{"type": "portal_action", "action": "add_other_plant",
                     "unit": {**UNIT, "state": "Maharashtra", "district": "Thane"}}]


def test_on_the_official_site_the_owner_types_the_plant_address():
    session = Session()
    session.official = True
    session.filled.add("business_name")
    runner, sent = runner_for(session)
    asyncio.run(confirm_plant_card(runner, session))
    sent.clear()
    result = asyncio.run(runner.portal_action("add_other_plant"))
    assert "Add Unit" in result and "Gala 4" in result
    assert sent == [{"type": "portal_action", "action": "add_other_plant"}]


def test_real_chromium_types_the_other_plant_and_replaces_the_office_one(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    unit = {**UNIT, "state": "Maharashtra", "district": "Thane"}

    async def run():
        async def send(event):
            return None

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.environ.get("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send)
            page = driver.page
            for name, value in (("business_name", "Sunita Catering"), ("address_flat", "12"),
                                ("address_village", "Kalyan"), ("address_city", "Kalyan"), ("pin", "421301"),
                                ("state", "Maharashtra"), ("district", "Thane")):
                await driver.fill(name, value)
            await driver.action("add_plant", demo=False)
            await page.wait_for_function("() => plants.length === 1 && plants[0].src === 'office'", timeout=20000)
            await driver.action("add_other_plant", False, unit)
            await page.wait_for_function("() => plants.length === 1 && plants[0].src === 'other'", timeout=20000)
            rows = await page.inner_text("#plant-list")
            await driver.close()
            await browser.close()
            return rows

    rows = asyncio.run(run())
    assert "Sunita Catering" in rows and "Gala 4, Ambarnath, MIDC Road, Ambarnath, Thane, Maharashtra - 421506" in rows
