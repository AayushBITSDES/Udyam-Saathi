"""Browser mode against a real Chromium (when Playwright and a Chromium are installed)."""

import asyncio
from contextlib import suppress
import os

import pytest

from app import main
from app.browser_portal import PortalDriver, post_js
from tests.conftest import calls, function_call, make_agent, say

# ------------------------------------------------------------------------------------------------------------
# Phase F against a real Chromium: keystroke fills, the owner's forwarded taps, and Submit guarded. Skipped
# unless Python Playwright and a Chromium are installed (CI installs both). Locally: pip install -r requirements-
# browser.txt && playwright install chromium (or set PORTAL_CHROMIUM)

PAN_FIELDS = [
    ("organisation_type", "Proprietary"), ("pan", "ABCDE1234F"), ("pan_name", "SUNITA DEVI"), ("pan_dob", "12/08/1986"),
]
REST = [
    ("itr_filed", "No"), ("gstin", "Exempted"), ("investment", "50000"), ("turnover", "300000"),
    ("business_name", "Sunita Catering"), ("mobile", "9876543210"), ("email", "s@example.com"),
    ("social_category", "OBC"), ("gender", "Female"), ("divyang", "No"), ("address_flat", "12"),
    ("address_village", "Kalyan"), ("address_city", "Kalyan"), ("pin", "421301"), ("state", "Maharashtra"),
    ("district", "Thane"), ("incorporation_date", "15/03/2024"), ("start_date", "15/03/2024"),
    ("bank_name", "State Bank of India"), ("ifsc", "SBIN0001624"), ("bank_account", "123456789012"),
    ("activity", "Services"), ("nic_code", "56210 Event catering"), ("workers_male", "0"), ("workers_female", "2"),
]


async def centre(page, selector):
    box = await page.locator(selector).bounding_box()
    return {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}


async def tap(driver, page, selector):
    await page.locator(selector).scroll_into_view_if_needed()
    await driver.owner_input({"kind": "click", **await centre(page, selector)})


def test_real_chromium_fills_by_keystroke_and_only_the_owner_submits(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    server = live_server
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent, frames = [], []

        async def send(event):
            sent.append(event)

        async def send_bytes(frame):
            frames.append(frame)

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, server, send, send_bytes=send_bytes)
            await driver.announce_submit_state()  # As the server does once the phone is in browser mode.
            await driver.start_screencast()
            page = driver.page
            # The page can reach its own server only.
            assert await page.evaluate("fetch('https://example.com').then(() => 'out', () => 'blocked')") == "blocked"
            assert await page.evaluate("fetch('/api/portal/data').then(r => r.ok)")
            await driver.fill("aadhaar", "234567890124")
            await driver.fill("name", "Sunita Devi")
            assert await page.input_value("#f-aadhaar") == "XXXX XXXX 0124"  # Typed, then masked on blur.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            for bad in ({"box": "aadhaar", "value": "12345"}, {"box": "submit", "value": "123456"}):
                await driver.owner_input({"kind": "otp", **bad})  # Ignored: not 6 digits, or not an OTP box.
            assert await page.input_value("#otp") == ""
            # Typed in the app's OTP sheet: the page's atomic placeOtp checks the active ticket and submits.
            ticket = await page.evaluate("otpChallenge && otpChallenge.ticket")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": "482913"})
            await page.wait_for_selector("#sec-pan:not([hidden])")
            for name, value in PAN_FIELDS:
                await driver.fill(name, "DEMOX0042Z" if name == "pan" else value)
            await driver.action("validate_pan", demo=False)
            await page.wait_for_selector("#pan-error:not([hidden])", timeout=10000)
            assert await page.is_hidden("#sec-rest")
            await driver.fill("pan_name", "Sunita Kumari Devi")
            await driver.action("validate_pan", demo=False)
            await page.wait_for_selector("#sec-rest:not([hidden])", timeout=10000)
            for name, value in REST:
                await driver.fill(name, value)
            await driver.action("add_plant", demo=False)
            await page.wait_for_function("() => !document.getElementById('btn-submit').disabled", timeout=60000)
            assert await page.evaluate("document.querySelector('input[name=gstin]:checked').value") == "Exempted"
            assert await page.input_value("#f-district") == "Thane"
            await driver.action("review_form", demo=False)
            review = next(event for event in sent if event["type"] == "review_images")
            assert review["ok"] and len(review["sections"]) == 7
            assert await page.is_enabled("#btn-submit")
            for selector in ("#btn-submit", "#confirm-ok", "#btn-final-submit"):
                with pytest.raises(PermissionError):
                    await driver.click(selector)
            assert await page.is_hidden("#confirm")
            # The review sheet's "Looks right": Submit scrolls into view and is marked; nothing is pressed.
            await page.evaluate("window.scrollTo(0, 0)")
            await driver.owner_input({"kind": "show_submit"})
            assert await page.evaluate("document.getElementById('btn-submit').classList.contains('is-pointed')")
            box = await page.locator("#btn-submit").bounding_box()
            assert 0 <= box["y"] and box["y"] + box["height"] <= 860
            assert await page.is_hidden("#confirm") and await page.is_hidden("#final-otp-box")
            await tap(driver, page, "#btn-submit")
            await page.wait_for_selector("#confirm:not([hidden])")
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_function("() => document.getElementById('confirm-text').textContent.includes('get the final OTP?')")
            assert await page.is_hidden("#final-otp-box")
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_selector("#final-otp-box:not([hidden])")
            final_ticket = await page.evaluate("otpChallenge && otpChallenge.ticket")
            await driver.owner_input({"kind": "otp", "box": "final", "ticket": final_ticket, "value": "907153"})
            await page.wait_for_selector("#certificate:not([hidden])", timeout=10000)
            for _ in range(20):  # The phone acks each frame it draws.
                await driver.owner_input({"kind": "ack"})
                await asyncio.sleep(0.05)
            await driver.close()
            await browser.close()
        return sent, frames

    sent, frames = asyncio.run(run())
    relayed = [event["data"]["type"] for event in sent if event["type"] == "portal_relay"
               and event["data"]["type"] != "submit_state"]
    assert relayed == ["otp_sent", "otp_verified", "pan_validated", "pan_validated", "otp_sent", "submitted"]
    answers = [e["data"] for e in sent if e.get("data", {}).get("type") == "pan_validated"]
    assert answers == [{"type": "pan_validated", "ok": False, "code": "name_mismatch"},
                       {"type": "pan_validated", "ok": True}]
    # The page tells the phone when Submit unlocks, so the review sheet never points at a disabled button.
    states = [event["data"]["ready"] for event in sent if event["type"] == "portal_relay"
              and event["data"]["type"] == "submit_state"]
    assert states[0] is False and states[-1] is True
    boxes = [event["data"].get("box") for event in sent if event["type"] == "portal_relay"
             and event["data"]["type"] == "otp_sent"]
    assert boxes == ["aadhaar", "final"]
    assert len(frames) >= 2 and all(frame[12:14] == b"\xff\xd8" for frame in frames)  # JPEGs behind the header.


def test_real_chromium_applies_a_pan_correction_before_validating_again(live_server, monkeypatch):
    """PAN fields lock once validated. A correction still reaches the form (through the page's own fill),
    clears the approval, and the next validation checks the corrected value."""
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async def send_bytes(_frame):
            return None

        def answers():
            return [e["data"].get("ok") for e in sent
                    if e["type"] == "portal_relay" and e["data"]["type"] == "pan_validated"]

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send, send_bytes=send_bytes)
            page = driver.page
            page.set_default_timeout(3000)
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
            assert await page.is_disabled("#f-pan_dob")  # Locked once validated.
            await driver.fill("pan_dob", "13/08/1986")  # The correction.
            await page.wait_for_function("() => document.getElementById('f-pan_dob').value === '13/08/1986'")
            await page.wait_for_selector("#pan-ok", state="hidden")  # The old approval is gone.
            assert not await page.is_disabled("#f-pan_dob")
            await driver.action("validate_pan", demo=False)
            await page.wait_for_function("() => !document.getElementById('pan-ok').hidden", timeout=10000)
            for _ in range(50):
                if len(answers()) == 2:
                    break
                await asyncio.sleep(0.05)
            await driver.close()
            await browser.close()
        return answers()

    assert asyncio.run(run()) == [True, True]


def test_real_chromium_reset_discards_queued_fills_and_clears_the_form(live_server, monkeypatch):
    """Pending fills must not land after a Reset, and the page's inputs must be empty afterwards."""
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        async def send(_event):
            return None

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send)
            page = driver.page
            driver.enqueue({"type": "portal_fill", "name": "aadhaar", "value": "234567890124"})
            driver.enqueue({"type": "portal_fill", "name": "name", "value": "Sunita Devi Rameshwar Enterprise"})
            driver.enqueue({"type": "portal_fill", "name": "business_name", "value": "Sunita Catering"})
            driver.enqueue({"type": "portal_fill", "name": "mobile", "value": "9876543210"})
            await asyncio.sleep(0.15)  # Let the first fill start typing while the rest sit in the queue.
            driver.enqueue({"type": "portal_reset"})
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(driver.jobs.join(), timeout=0.6)
            await page.evaluate("() => new Promise(r => setTimeout(r, 20))")
            after_reset = {
                field: await page.input_value(f"#f-{field}")
                for field in ("aadhaar", "name", "business_name", "mobile")
            }
            driver.enqueue({"type": "portal_fill", "name": "name", "value": "Asha"})
            await asyncio.wait_for(driver.jobs.join(), timeout=5.0)
            after_new = await page.input_value("#f-name")
            await driver.close()
            await browser.close()
        return after_reset, after_new

    after_reset, after_new = asyncio.run(run())
    assert after_reset == {"aadhaar": "", "name": "", "business_name": "", "mobile": ""}
    assert after_new == "Asha"


def test_real_chromium_closed_page_notifies_and_reopen_refills_without_otp(live_server, ws_client, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    # Verify a real Chromium binary can launch before running the WebSocket flow.
    async def check_chromium():
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            await browser.close()

    asyncio.run(check_chromium())

    real_open = main.open_driver
    drivers = []

    async def capture_open(*args, **kwargs):
        driver = await real_open(*args, **kwargs)
        if driver is not None:
            drivers.append(driver)
        return driver

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_BASE_URL", live_server)
    monkeypatch.setattr(main, "open_driver", capture_open)

    agent, _ = make_agent(
        calls(function_call("fill_portal", names=["aadhaar"])), say("Enter your name."),
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])), say("Please check your name."),
        calls(function_call("confirm_fields", names=["name"]),
              function_call("portal_action", action="generate_otp")), say("Enter the OTP."),
        say("OTP verified."),
        say("Checking."),
    )
    import json

    def recv_json(sock):
        while True:
            msg = sock.receive()
            if "text" in msg:
                return json.loads(msg["text"])

    def turn(sock, message_type, **message):
        sock.send_json({"type": message_type, **message})
        events = []
        while True:
            reply = recv_json(sock)
            events.append(reply)
            if reply == {"type": "thinking", "on": False}:
                return events

    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        recv_json(socket)  # hello
        assert recv_json(socket)["mode"] == "browser"
        turn(socket, "secure_value", kind="aadhaar", value="234567890124")
        cards = turn(socket, "user_text", text="Sunita Devi")
        card_id = next(e["id"] for e in cards if e["type"] == "readback")
        turn(socket, "user_text", text="haan sahi hai", card=card_id)

        async def verify_first_page():
            page = drivers[0].page
            await page.wait_for_selector("#otp-box:not([hidden])", timeout=10000)
            ticket = await page.evaluate("otpChallenge && otpChallenge.ticket")
            await drivers[0].owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": "482913"})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])", timeout=10000)
            return await page.input_value("#f-name")

        assert client.portal.call(verify_first_page) == "Sunita Devi"
        turn(socket, "portal_event", event="otp_verified")

        # Close the real Chromium page directly and assert the closed notice arrives.
        client.portal.call(drivers[0].page.close)
        client.portal.call(asyncio.sleep, 0.05)
        after_close = turn(socket, "user_text", text="check")
        assert {"type": "portal_closed"} in after_close

        # Reopen and verify the new page DOM has the confirmed values back and OTP is NOT verified.
        socket.send_json({"type": "portal_reopen"})
        while True:
            ev = recv_json(socket)
            if ev.get("type") == "portal_mode":
                assert ev == {"type": "portal_mode", "mode": "browser"}
                break

        async def inspect_reopened_page():
            page = drivers[1].page
            await page.wait_for_function(
                "() => document.getElementById('f-name').value === 'Sunita Devi' "
                "&& document.getElementById('f-aadhaar').value === 'XXXX XXXX 0124'",
                timeout=10000,
            )
            return await page.input_value("#f-name"), await page.input_value("#f-aadhaar"), await page.is_hidden("#aadhaar-ok")

        name_val, aadhaar_val, otp_hidden = client.portal.call(inspect_reopened_page)
        assert name_val == "Sunita Devi"
        assert aadhaar_val == "XXXX XXXX 0124"
        assert otp_hidden is True


def test_real_chromium_acknowledges_each_fill_only_when_the_page_takes_it(live_server, monkeypatch):
    """F008: a driver-typed fill is acknowledged after the box holds the value, a fill posted to the page
    when the page's queue finishes it, an unknown field and a reset-dropped queue as not taken. The
    acknowledgement carries the attempt id only, never the value."""
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        acks = []

        async def send(_event):
            return None

        async def send_bytes(_frame):
            return None

        async def until_ack(fill_id, timeout=10.0):
            for _ in range(int(timeout * 10)):
                if fill_id in dict(acks):
                    return dict(acks)[fill_id]
                await asyncio.sleep(0.1)
            raise AssertionError(f"no acknowledgement for {fill_id}")

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send, send_bytes=send_bytes)
            driver.fill_done = lambda fill_id, ok: acks.append((fill_id, ok))
            page = driver.page
            page.set_default_timeout(5000)
            await driver.apply({"type": "portal_fill", "name": "name", "value": "Sunita Devi", "fill": "typed-1"})
            assert await until_ack("typed-1") is True
            assert await page.input_value("#f-name") == "Sunita Devi"
            await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": "234567890124",
                                "revision": "rev-1", "fill": "posted-1"})
            assert await until_ack("posted-1") is True
            assert await page.evaluate("document.getElementById('f-aadhaar').dataset.raw") == "234567890124"
            await driver.apply({"type": "portal_fill", "name": "nope", "value": "x", "fill": "bad-1"})
            assert await until_ack("bad-1") is False
            driver.enqueue({"type": "portal_fill", "name": "business_name", "value": "Sunita Catering",
                            "fill": "queued-1"})
            driver.enqueue({"type": "portal_reset"})
            await asyncio.wait_for(driver.jobs.join(), timeout=5)
            assert await until_ack("queued-1") is False
            await driver.close()
            await browser.close()
        return acks

    acks = asyncio.run(run())
    assert acks[:3] == [("typed-1", True), ("posted-1", True), ("bad-1", False)]


def test_a_message_the_page_never_receives_fails_after_the_time_limit(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    message = {"type": "probe"}  # The portal ignores an unknown type.
    Error = playwright.Error  # Playwright's own rejection, not the outer deadline's TimeoutError.

    async def run():
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            page = await browser.new_page()
            await page.goto(live_server + "/portal/")
            # Each wait has its own outer deadline, so a broken timer fails the test instead of hanging it.
            await asyncio.wait_for(page.evaluate(post_js(2000), message), 5)  # Delivered: resolves.
            await page.evaluate("() => { window.postMessage = () => {}; }")  # Never delivered.
            with pytest.raises(Error, match="did not receive the message"):
                await asyncio.wait_for(page.evaluate(post_js(200), message), 5)
            await browser.close()

    asyncio.run(run())
