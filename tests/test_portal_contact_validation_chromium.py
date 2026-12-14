"""F033: the practice portal validates mobile and email edited straight on it, with the checked boxes' rules.

A bad hand edit shows its own error under the field, is named under Submit, and keeps Submit off until the
owner corrects it. The scripted Demo's placeholder number passes only on a fill the Demo itself sent
(demo:true); typing the same digits by hand, or a plain fill of them, fails like any other number. The
government-site driver is not involved here: this is the practice portal only.
"""

import asyncio
import os

import pytest

from app.browser_portal import PortalDriver
from app.session import Session
from tests.test_browser_portal import FakePage, driver_for
from tests.test_browser_portal_chromium import PAN_FIELDS, REST

PLACEHOLDER = "0000000042"


def test_only_a_demo_session_flags_its_mobile_fill():
    flagged = Session(demo=True).portal_fill("mobile", PLACEHOLDER)
    assert flagged == {"type": "portal_fill", "name": "mobile", "value": PLACEHOLDER, "demo": True}
    assert Session().portal_fill("mobile", PLACEHOLDER) == {
        "type": "portal_fill", "name": "mobile", "value": PLACEHOLDER,
    }
    assert "demo" not in Session(demo=True).portal_fill("email", "s@example.com")


def test_a_demo_fill_is_handed_to_the_page_marked_as_demo():
    async def go():
        page = FakePage()
        driver = driver_for(page)
        await driver.apply({"type": "portal_fill", "name": "mobile", "value": PLACEHOLDER, "demo": True})
        after_demo = list(page.log)
        await driver.fill("mobile", PLACEHOLDER)  # A plain fill still goes by keystrokes, unmarked.
        await driver.close()
        return after_demo, page.log

    after_demo, log = asyncio.run(go())
    assert ("post", {"type": "fill", "name": "mobile", "value": PLACEHOLDER, "demo": True}) in after_demo
    assert not any(entry[0] == "type" for entry in after_demo)  # Nothing typed: the page set it as a Demo fill.
    assert any(entry[0] == "type" for entry in log)  # The plain fill was typed, like any other.


async def edit(page, selector, value):
    """The owner retypes a field on the portal itself, then leaves it."""
    await page.locator(selector).fill(value)
    await page.locator(selector).evaluate("el => el.blur()")


async def submit_state(page, enabled):
    check = ("() => !document.getElementById('btn-submit').disabled" if enabled
             else "() => document.getElementById('btn-submit').disabled")
    await page.wait_for_function(check, timeout=10000)


def test_practice_portal_blocks_bad_contact_edits_until_corrected(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async def send_bytes(_frame):
            return None

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send, send_bytes=send_bytes)
            page = driver.page
            page.set_default_timeout(10000)
            # A complete, valid form (the flow in test_browser_portal_chromium.py), so Submit is on.
            await driver.fill("aadhaar", "234567890124")
            await driver.fill("name", "Sunita Devi")
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            ticket = await page.evaluate("otpChallenge && otpChallenge.ticket")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": "482913"})
            await page.wait_for_selector("#sec-pan:not([hidden])")
            for name, value in PAN_FIELDS:
                await driver.fill(name, value)
            await driver.action("validate_pan", demo=False)
            await page.wait_for_selector("#sec-rest:not([hidden])", timeout=10000)
            for name, value in REST:
                await driver.fill(name, value)
            await driver.action("add_plant", demo=False)
            await page.wait_for_function("() => !document.getElementById('btn-submit').disabled", timeout=60000)
            assert await page.is_hidden("#mobile-error") and await page.is_hidden("#email-error")

            # Do not silently truncate a pasted 11-digit number to a valid-looking 10-digit one.
            for bad in ("5876543210", "98765", "98765432101"):
                await edit(page, "#f-mobile", bad)
                assert await page.input_value("#f-mobile") == bad
                await page.wait_for_selector("#mobile-error:not([hidden])")
                assert "10 digits starting with 6, 7, 8 or 9" in await page.locator("#mobile-error").inner_text()
                assert "10 digits starting with 6, 7, 8 or 9" in await page.locator("#submit-missing").inner_text()
                await submit_state(page, enabled=False)
            await edit(page, "#f-mobile", "+91 61234-56789")
            assert await page.input_value("#f-mobile") == "6123456789"
            await page.wait_for_selector("#mobile-error", state="hidden")
            await submit_state(page, enabled=True)

            # Email: the checked box's shape, so "a@b" and "a@b..com" are refused until a real address.
            for bad in ("a@b", "a@b..com"):
                await edit(page, "#f-email", bad)
                await page.wait_for_selector("#email-error:not([hidden])")
                assert "valid email" in await page.locator("#email-error").inner_text()
                await submit_state(page, enabled=False)
            await edit(page, "#f-email", "owner@example.com")
            await page.wait_for_selector("#email-error", state="hidden")
            await submit_state(page, enabled=True)

            # The Demo placeholder typed by hand is just a bad number starting with 0.
            await edit(page, "#f-mobile", PLACEHOLDER)
            await page.wait_for_selector("#mobile-error:not([hidden])")
            await submit_state(page, enabled=False)

            # A plain (non-Demo) fill of it does not pass either: the driver types it in like any value.
            driver.enqueue({"type": "portal_fill", "name": "mobile", "value": PLACEHOLDER})
            await asyncio.wait_for(driver.jobs.join(), timeout=10)
            assert await page.input_value("#f-mobile") == PLACEHOLDER
            await page.wait_for_selector("#mobile-error:not([hidden])")
            await submit_state(page, enabled=False)

            # Only the Demo's own marked fill lets the placeholder through Submit.
            driver.enqueue({"type": "portal_fill", "name": "mobile", "value": PLACEHOLDER, "demo": True})
            await asyncio.wait_for(driver.jobs.join(), timeout=10)
            await page.wait_for_selector("#mobile-error", state="hidden")
            await submit_state(page, enabled=True)

            # Even pasting the same digits is an owner edit and invalidates the Demo exception.
            await page.dispatch_event("#f-mobile", "input")
            await submit_state(page, enabled=False)
            await edit(page, "#f-mobile", "7123456789")
            await submit_state(page, enabled=True)
            await edit(page, "#f-mobile", PLACEHOLDER)
            await page.wait_for_selector("#mobile-error:not([hidden])")
            await submit_state(page, enabled=False)

            await driver.close()
            await browser.close()

    asyncio.run(run())
