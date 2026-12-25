"""The Aadhaar OTP verifies the number and name as they were: a correction to either needs a fresh OTP, on the
page, on the server, and in the Demo."""

import asyncio
import os
from types import SimpleNamespace

import pytest

from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

from app import demo_script
from app.browser_portal import PortalDriver
from app.turns import demo_message
from app.demo import NOT_READY, run_demo
from app.session import Fact, Session
from app.tools import ToolRunner


def test_only_a_changed_aadhaar_number_or_name_clears_the_verification():
    session = Session()
    session.store_vault("aadhaar", "234567890124")
    assert not session.mark_filled("aadhaar", "234567890124")  # Not verified yet: nothing to clear.
    session.mark_filled("name", "Sunita Devi")
    assert session.verify_otp(session.otp_revisions.copy())
    assert not session.mark_filled("aadhaar", "234567890124")  # The same number again.
    assert not session.mark_filled("name", " Sunita Devi ")
    assert not session.mark_filled("pan_dob", "13/08/1986")
    assert session.otp_verified and not session.otp_cleared
    assert session.mark_filled("name", "Sunita Devi Patil")
    assert not session.otp_verified and session.otp_cleared
    assert session.verify_otp(session.otp_revisions.copy())
    assert session.otp_verified and not session.otp_cleared


@pytest.mark.parametrize("source", ["secure_value", "document"])
def test_late_otp_cannot_verify_an_unfilled_replacement_or_a_return_to_the_first_number(ws_client, source):
    original, replacement = "234567890124", "345678901235"
    place = calls(function_call("fill_portal", names=["aadhaar"]))
    agent, responses = make_agent(place, say("OTP requested."), say("Updated."), place, say("Placed."), say("Verified."))
    speech = ScriptedSpeech(fields={"aadhaar": replacement})
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as sock:
        entered = send_turn(sock, "secure_value", kind="aadhaar", value=original)
        old = next(e["revision"] for e in entered if e["type"] == "portal_fill")
        if source == "document":
            corrected = send_turn(sock, "document", kind="aadhaar", mime="image/jpeg", b64="aW1n")
        else:
            corrected = send_turn(sock, "secure_value", kind="aadhaar", value=replacement)
        assert all(e["type"] != "portal_fill" for e in corrected)
        for proof in (None, {}, {"aadhaar": old}):
            ignored = send_turn(sock, "portal_event", event="otp_verified", revision=proof)
            assert all(e["type"] == "thinking" for e in ignored)
        restored = send_turn(sock, "secure_value", kind="aadhaar", value=original)
        new = next(e["revision"] for e in restored if e["type"] == "portal_fill")
        assert new != old
        send_turn(sock, "portal_event", event="otp_verified", revision={"aadhaar": old})
        assert len(responses.calls) == 5
        send_turn(sock, "portal_event", event="otp_verified", revision={"aadhaar": new})
        assert "verified" in responses.calls[-1]["input"][-1]["content"]
        sock.send_json({"type": "portal_event", "event": "otp_cleared", "revision": {"aadhaar": old}})
        send_turn(sock, "secure_value", kind="aadhaar", value=replacement)
        assert "New conversation" in sock.receive_json()["message"]


@pytest.mark.parametrize("official", [False, True])
def test_only_the_official_form_needs_to_open_for_aadhaar_otp(official):
    async def go():
        session, sent = Session(official=official), []
        session.mark_filled("aadhaar", "234567890124")
        session.mark_filled("name", "Sunita Devi")

        async def send(event):
            sent.append(event)

        await ToolRunner(session, send).portal_action("generate_otp")
        return sent

    expected = [{"type": "portal_action", "action": "generate_otp"}]
    if official:
        expected.append({"type": "show_tab", "tab": "portal"})
    assert asyncio.run(go()) == expected


def test_a_corrected_aadhaar_number_asks_for_a_new_otp():
    async def go():
        session, sent = Session(demo=True), []

        async def send(event):
            sent.append(event)

        runner = ToolRunner(session, send)
        session.store_vault("aadhaar", "234567890124")
        session.facts["name"] = Fact("Sunita Devi", "confirmed")
        assert "OTP" not in await runner.fill_portal(["aadhaar", "name"])
        await runner.portal_action("generate_otp")
        assert session.verify_otp(session.otp_revisions.copy())
        assert "already verified" in await runner.portal_action("generate_otp")
        session.store_vault("aadhaar", "234567890125")  # The owner corrects it in the secure box.
        note = await runner.fill_portal(["aadhaar"])
        sent.clear()
        reply = await runner.portal_action("generate_otp")
        return note, reply, sent

    note, reply, sent = asyncio.run(go())
    assert "Sent to the portal" in note
    assert "already verified" not in reply
    assert any(e.get("action") == "generate_otp" for e in sent)


def demo_with_aadhaar_correction(monkeypatch, answers: int):
    """A Demo whose portal verifies the first `answers` OTP requests; a viewer corrects the Aadhaar number in
    the secure box after it was verified."""
    monkeypatch.setattr(demo_script, "PAN_WAIT", 0.2)
    monkeypatch.setattr(demo_script, "OTP_WAIT", 0.3)
    session, events = Session(), []
    no_ai = SimpleNamespace(client=None)
    corrected, left = False, answers

    async def portal_event(**message):
        await demo_message(session, send, no_ai, None, {"type": "portal_event", **message})

    async def send(event):
        nonlocal left
        events.append(event)
        if event.get("type") == "portal_fill":  # The stand-in portal takes every fill it is sent.
            session.apply_fill_ack(event.get("fill"), True)
        if event.get("action") == "generate_otp" and left:
            left -= 1
            asyncio.ensure_future(portal_event(event="otp_verified", revision=session.otp_revisions.copy()))
        elif event.get("action") == "validate_pan":
            asyncio.ensure_future(portal_event(event="pan_validated", ok=True))

    async def sleep(_seconds):
        nonlocal corrected
        await asyncio.sleep(0)
        if not corrected and session.otp_verified and "gender" in session.facts:
            corrected = True
            message = {"type": "secure_value", "kind": "aadhaar", "value": "234567890125"}
            await demo_message(session, send, no_ai, None, message)

    asyncio.run(run_demo(session, send, sleep=sleep))
    said = [event["text"] for event in events if event["type"] == "assistant"]
    otps = [event for event in events if event.get("action") == "generate_otp"]
    return session, said, otps, corrected


def test_the_demo_gets_a_new_otp_after_an_aadhaar_correction(monkeypatch):
    session, said, otps, corrected = demo_with_aadhaar_correction(monkeypatch, answers=2)
    assert corrected and len(otps) == 2
    assert session.otp_verified and said[-1].startswith("The form is ready")


def test_the_demo_is_not_ready_without_the_new_otp(monkeypatch):
    session, said, otps, corrected = demo_with_aadhaar_correction(monkeypatch, answers=1)
    assert corrected and len(otps) == 2 and said[-1] == NOT_READY["en"]
    assert "needs a new OTP" in session.demo_ctl.note()


def test_real_chromium_wants_a_new_otp_after_an_aadhaar_correction(live_server, monkeypatch):
    """The Aadhaar block locks once the OTP is verified. A corrected number still reaches it (through the page's
    own fill), unlocks it and drops the old verification, and only a new OTP verifies it again."""
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async def send_bytes(_frame):
            return None

        def verified():
            return sum(1 for e in sent if e["type"] == "portal_relay" and e["data"]["type"] == "otp_verified")

        async def verify():
            await page.wait_for_selector("#otp-box:not([hidden])")
            ticket = await page.evaluate("otpChallenge && otpChallenge.ticket")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": "482913"})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])")

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send, send_bytes=send_bytes)
            page = driver.page
            page.set_default_timeout(5000)
            await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": "234567890124", "revision": "first"})
            await driver.apply({"type": "portal_fill", "name": "name", "value": "Sunita Devi", "revision": "owner"})
            await driver.action("generate_otp", demo=False)
            await verify()
            assert await page.is_disabled("#f-aadhaar")  # Locked once verified.
            await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": "234567890125", "revision": "next"})
            await page.wait_for_selector("#aadhaar-ok", state="hidden")  # The old verification is gone.
            raw = await page.evaluate("document.getElementById('f-aadhaar').dataset.raw")
            assert raw == "234567890125"
            assert not await page.is_disabled("#btn-generate-otp")
            pan = await page.evaluate("panValidationError().code")
            await driver.action("generate_otp", demo=False)
            await verify()
            for _ in range(50):
                if verified() == 2:
                    break
                await asyncio.sleep(0.05)
            await driver.close()
            await browser.close()
        return pan, [e["data"]["revision"] for e in sent if e.get("data", {}).get("type") == "otp_verified"]

    assert asyncio.run(run()) == ("no_otp", [{"aadhaar": "first", "name": "owner"}, {"aadhaar": "next", "name": "owner"}])


def test_real_chromium_drops_a_pending_otp_when_the_aadhaar_details_change(live_server, monkeypatch):
    """An OTP sent for one Aadhaar number and name never verifies another: not from the box, and not while its
    check is already under way."""
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async def send_bytes(_frame):
            return None

        def relayed(kind):
            return sum(1 for e in sent if e["type"] == "portal_relay" and e["data"]["type"] == kind)

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send, send_bytes=send_bytes)
            page = driver.page
            page.set_default_timeout(5000)
            await driver.fill("aadhaar", "234567890126")
            await driver.fill("aadhaar", "234567890124")  # A correction replaces the masked number, never appends.
            await page.wait_for_function("() => document.getElementById('f-aadhaar').dataset.raw === '234567890124'")
            await driver.fill("name", "Sunita Devi")
            # 1. The OTP is in the box when the name changes.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await driver.fill("name", "Sunita Devi Patil")
            await page.wait_for_selector("#otp-box", state="hidden")
            await page.evaluate("() => { document.getElementById('otp').value = '482913'; return validateOtp(); }")
            assert await page.evaluate("otpVerified") is False
            # 2. Its check is under way (the postback) when the owner edits the Aadhaar number.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await page.evaluate("""() => {
                document.getElementById('otp').value = '482913';
                validateOtp();
                const el = document.getElementById('f-aadhaar');
                el.value = '234567890125';
                el.dispatchEvent(new Event('input'));
            }""")
            await asyncio.sleep(0.8)
            assert await page.evaluate("otpVerified") is False
            assert await page.is_hidden("#aadhaar-ok")
            # 3. A pending portal_fill correction also drops the OTP box and rotates its revision.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": "234567890128", "revision": "r-pend"})
            await page.wait_for_selector("#otp-box", state="hidden")
            await page.evaluate("() => { document.getElementById('otp').value = '482913'; return validateOtp(); }")
            assert await page.evaluate("otpVerified") is False
            # 4. A new OTP for the current details verifies them under the latest revision.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            ticket = await page.evaluate("otpChallenge && otpChallenge.ticket")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": "482913"})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])")
            for _ in range(50):
                if relayed("otp_verified"):
                    break
                await asyncio.sleep(0.05)
            await driver.close()
            await browser.close()
        verified_revs = [e["data"]["revision"] for e in sent if e.get("data", {}).get("type") == "otp_verified"]
        return relayed("otp_cleared"), verified_revs

    assert asyncio.run(run()) == (3, [{"aadhaar": "r-pend"}])


def test_real_chromium_presses_generate_otp_only_after_a_queued_correction(live_server, monkeypatch):
    """A correction goes through the page's queue; Generate OTP sent right after it waits for it, so the OTP is
    for the corrected number and the correction does not cancel it."""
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
            page.set_default_timeout(5000)
            await driver.fill("aadhaar", "234567890124")
            await driver.fill("name", "Sunita Devi")
            await driver.fill("aadhaar", "234567890125")  # Queued on the page.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await asyncio.sleep(1.0)  # Long enough for a late correction to have cancelled it.
            still_open = await page.is_visible("#otp-box")
            raw = await page.evaluate("document.getElementById('f-aadhaar').dataset.raw")
            ticket = await page.evaluate("otpChallenge && otpChallenge.ticket")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": "482913"})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])")
            await driver.close()
            await browser.close()
        cleared = [e for e in sent if e["type"] == "portal_relay" and e["data"]["type"] == "otp_cleared"]
        return still_open, raw, cleared

    assert asyncio.run(run()) == (True, "234567890125", [])
