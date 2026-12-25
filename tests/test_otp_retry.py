"""A wrong OTP, an expired OTP and a resent OTP, on both of the form's OTP boxes and on the phone in every
language: each gets a clear message, the owner can carry on, and the code itself never leaves the form's box.
The real-browser tests are skipped unless Python Playwright and a Chromium are installed (CI installs both and
fails on a skip). The practice form treats 000000 as a wrong code and an OTP as expired after 10 minutes."""

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import pytest

from app.browser_portal import PortalDriver
from app.official_portal import OfficialDriver
from tests.test_browser_portal import FakeCdp, FakePage, driver_for
from tests.test_browser_portal_chromium import PAN_FIELDS, REST, centre, tap

WRONG, RIGHT, SHORT = "000000", "482913", "48291"
LANGS = ("en", "hi", "gu", "bn", "mr", "pa", "kn", "te", "ta", "ml")
KEYS = ("otpWrong", "otpExpired", "otpShort", "otpResent", "otpResend")
WEB = Path(__file__).resolve().parent.parent / "web"


@pytest.fixture
def server(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return live_server


@asynccontextmanager
async def chromium():
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        try:
            browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except Exception as exc:
            pytest.skip(f"No Chromium: {type(exc).__name__}")
        try:
            yield browser
        finally:
            await browser.close()


async def open_form(browser, server, send):
    """The practice form as browser mode runs it, on a clock the test can move forward."""
    context = await browser.new_context(viewport={"width": 412, "height": 860}, device_scale_factor=1)
    await context.clock.install()
    driver = await PortalDriver.start(context, server, send, None)
    driver.page.set_default_timeout(10000)
    return driver


def relayed(sent):
    return [event["data"] for event in sent if event["type"] == "portal_relay"]


def rejections(sent):
    return [data for data in relayed(sent) if data["type"] == "otp_rejected"]


async def until(check, seconds=10.0):
    for _ in range(int(seconds / 0.05)):
        if check():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("Timed out waiting for the form.")


async def start_aadhaar_otp(driver):
    await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": "234567890124", "revision": "a"})
    await driver.apply({"type": "portal_fill", "name": "name", "value": "Sunita Devi", "revision": "n"})
    await driver.action("generate_otp", demo=False)
    await driver.page.wait_for_selector("#otp-box:not([hidden])")


def test_the_aadhaar_otp_box_refuses_a_wrong_or_expired_code_and_a_resent_one_verifies(server):
    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async with chromium() as browser:
            driver = await open_form(browser, server, send)
            page = driver.page
            await start_aadhaar_otp(driver)
            note = await page.inner_text("#otp-box .note")
            ticket = relayed(sent)[-1]["ticket"]
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": WRONG})
            await until(lambda: len(rejections(sent)) == 1)
            wrong = await page.inner_text("#otp-error")
            await page.clock.fast_forward("10:01")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": ticket, "value": RIGHT})
            await until(lambda: len(rejections(sent)) == 2)
            expired = await page.inner_text("#otp-error")
            verified_early = await page.is_visible("#aadhaar-ok")
            await driver.owner_input({"kind": "otp_resend", "box": "final"})  # Not open: nothing to resend.
            await driver.owner_input({"kind": "otp_resend", "box": "aadhaar"})
            await until(lambda: relayed(sent)[-1].get("resent") is True)
            resent = (await page.input_value("#otp"), await page.is_visible("#otp-error"),
                      await page.inner_text("#otp-resent"))
            fresh = relayed(sent)[-1]["ticket"]
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": fresh, "value": RIGHT})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])")
            await until(lambda: relayed(sent)[-1]["type"] == "otp_verified")
            await driver.close()
        return sent, note, wrong, expired, verified_early, resent

    sent, note, wrong, expired, verified_early, resent = asyncio.run(run())
    assert "any 6 digits work" in note and WRONG in note and "10 minutes" in note
    assert wrong == "Invalid OTP. Please enter the correct OTP."
    assert "expired" in expired and "Resend OTP" in expired
    assert not verified_early
    assert resent == ("", False, "A new OTP has been sent to your mobile.")
    assert [data["type"] for data in relayed(sent)] == [
        "otp_sent", "otp_rejected", "otp_rejected", "otp_sent", "otp_verified"]
    assert rejections(sent) == [{"type": "otp_rejected", "box": "aadhaar", "reason": "wrong"},
                                {"type": "otp_rejected", "box": "aadhaar", "reason": "expired"}]
    assert {k: v for k, v in relayed(sent)[3].items() if k != "ticket"} == {
        "type": "otp_sent", "box": "aadhaar", "resent": True}
    assert relayed(sent)[3].get("ticket") and relayed(sent)[3]["ticket"] != relayed(sent)[0].get("ticket")
    assert WRONG not in json.dumps(sent) and RIGHT not in json.dumps(sent)  # Only why, never the code.


@pytest.mark.parametrize("presses", ["validateOtp(); generateOtp(false);", "generateOtp(false); validateOtp();"])
def test_an_expired_code_never_verifies_when_generate_and_validate_overlap(server, presses):
    # Validate checks the code typed for the old OTP. A Generate during its postback must not make it count.
    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async with chromium() as browser:
            driver = await open_form(browser, server, send)
            page = driver.page
            await start_aadhaar_otp(driver)
            await page.clock.fast_forward("10:01")
            await page.fill("#otp", RIGHT)
            await page.evaluate(f"() => {{ {presses} }}")
            await page.wait_for_function("() => !validating && !generating", timeout=10000)
            await asyncio.sleep(0.3)
            verified = await page.is_visible("#aadhaar-ok")
            await driver.close()
        return sent, verified

    sent, verified = asyncio.run(run())
    assert not verified
    assert "otp_verified" not in [data["type"] for data in relayed(sent)]



def test_the_final_otp_box_refuses_a_wrong_or_expired_code_and_a_resent_one_submits(server):
    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async with chromium() as browser:
            driver = await open_form(browser, server, send)
            page = driver.page
            await start_aadhaar_otp(driver)
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": relayed(sent)[-1]["ticket"], "value": RIGHT})
            await page.wait_for_selector("#sec-pan:not([hidden])")
            for name, value in PAN_FIELDS:
                await driver.fill(name, value)
            await driver.action("validate_pan", demo=False)
            await page.wait_for_selector("#sec-rest:not([hidden])")
            for name, value in REST:
                await driver.fill(name, value)
            await driver.action("add_plant", demo=False)
            await page.wait_for_function("() => !document.getElementById('btn-submit').disabled", timeout=60000)
            await tap(driver, page, "#btn-submit")
            await page.wait_for_selector("#confirm:not([hidden])")
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_function("() => document.getElementById('confirm-text').textContent.includes('final OTP')")
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_selector("#final-otp-box:not([hidden])")
            note = await page.inner_text("#final-otp-box .note")
            final_ticket = relayed(sent)[-1]["ticket"]
            await driver.owner_input({"kind": "otp", "box": "final", "ticket": final_ticket, "value": WRONG})
            await until(lambda: len(rejections(sent)) == 1)
            wrong = await page.inner_text("#final-otp-error")
            await page.clock.fast_forward("10:01")
            await driver.owner_input({"kind": "otp", "box": "final", "ticket": final_ticket, "value": RIGHT})
            await until(lambda: len(rejections(sent)) == 2)
            expired = await page.inner_text("#final-otp-error")
            issued_early = await page.is_visible("#certificate")
            await driver.owner_input({"kind": "otp_resend", "box": "aadhaar"})  # Verified long ago: nothing.
            await driver.owner_input({"kind": "otp_resend", "box": "final"})
            await until(lambda: relayed(sent)[-1].get("resent") is True)
            resent = await page.inner_text("#final-otp-resent")
            fresh_final = relayed(sent)[-1]["ticket"]
            await driver.owner_input({"kind": "otp", "box": "final", "ticket": fresh_final, "value": RIGHT})
            await page.wait_for_selector("#certificate:not([hidden])")
            await until(lambda: relayed(sent)[-1]["type"] == "submitted")
            await driver.close()
        return sent, note, wrong, expired, issued_early, resent

    sent, note, wrong, expired, issued_early, resent = asyncio.run(run())
    assert "any 6 digits work" in note and WRONG in note
    assert wrong == "Invalid OTP. Please enter the correct OTP."
    assert "expired" in expired and not issued_early
    assert resent == "A new OTP has been sent to your mobile."
    assert [data["type"] for data in relayed(sent)] == [
        "otp_sent", "otp_verified", "pan_validated", "submit_state", "otp_sent", "otp_rejected", "otp_rejected",
        "otp_sent", "submitted"]
    assert rejections(sent) == [{"type": "otp_rejected", "box": "final", "reason": "wrong"},
                                {"type": "otp_rejected", "box": "final", "reason": "expired"}]
    assert {k: v for k, v in relayed(sent)[7].items() if k != "ticket"} == {
        "type": "otp_sent", "box": "final", "resent": True}
    assert relayed(sent)[7].get("ticket") and relayed(sent)[7]["ticket"] != relayed(sent)[4].get("ticket")
    assert WRONG not in json.dumps(sent) and RIGHT not in json.dumps(sent)


# ------------------------------------------------------------------------------------------------------------
# The phone, in each of the 10 languages.

async def open_phone(browser, server, code, clock=False):
    context = await browser.new_context(viewport={"width": 390, "height": 844})
    if clock:
        await context.clock.install()
    page = await context.new_page()
    page.sent, page.errors = [], []
    page.on("pageerror", lambda exc: page.errors.append(str(exc)))
    page.on("websocket", lambda ws: ws.on("framesent", lambda payload: page.sent.append(payload)))
    await page.goto(server)
    await page.wait_for_function("() => window.Udyam && window.Udyam.state.ws && window.Udyam.state.ws.readyState === 1")
    await page.click(f'#lang-grid .lang-card[data-code="{code}"]')
    await page.click("#btn-lang-proceed")
    await page.wait_for_function("() => document.getElementById('phone').dataset.screen === 'chat'")
    return context, page


async def shown(page, selector, text):
    await page.wait_for_function(
        "([sel, text]) => { const n = document.querySelector(sel); return !!n && !n.hidden && n.textContent === text; }",
        arg=[selector, text], timeout=10000)


def secrets_stayed_in_the_form(page, transcript):
    frames = "".join(str(frame) for frame in page.sent)
    return (WRONG not in frames and RIGHT not in frames and "otp_rejected" not in frames
            and WRONG not in transcript and RIGHT not in transcript and page.errors == [])


def test_typed_in_the_practice_form_each_otp_problem_is_explained_in_the_owners_language(server):
    """The form keeps its own English message; the phone says what happened, and that Resend fixes an expired
    code, in the language the owner picked. None of it reaches the server or the chat."""

    async def run():
        results = {}
        async with chromium() as browser:
            for code in LANGS:
                context, page = await open_phone(browser, server, code, clock=True)
                strings = await page.evaluate(f"() => window.Udyam.strings[{json.dumps(code)}]")
                await page.click("#tab-portal")
                frame = page.frame_locator("#portal-frame")
                await frame.locator("#f-aadhaar").fill("234567890124")
                await frame.locator("#f-aadhaar").blur()
                await frame.locator("#f-name").fill("Sunita Devi")
                await frame.locator("#btn-generate-otp").click()
                await page.wait_for_selector("#secure-sheet", state="visible")
                await page.evaluate("Udyam.secure.closeSecureSheet()")  # Exercise the form's manual fallback.
                await page.click("#tab-portal")
                await frame.locator("#otp-box").wait_for(state="visible")

                async def enter(value):
                    await frame.locator("#otp").fill(value)
                    await frame.locator("#btn-validate-otp").click()

                await enter(SHORT)
                await shown(page, "#portal-otp-note", strings["otpShort"])
                await enter(WRONG)
                await shown(page, "#portal-otp-note", strings["otpWrong"])
                on_screen = await page.is_visible("#portal-otp-note")
                await page.clock.fast_forward("10:01")
                await enter(RIGHT)
                await shown(page, "#portal-otp-note", strings["otpExpired"])
                await frame.locator("#btn-resend-otp").click()
                await shown(page, "#portal-otp-note", strings["otpResent"])
                await enter(RIGHT)
                await frame.locator("#aadhaar-ok").wait_for(state="visible")
                await page.wait_for_selector("#portal-otp-note", state="hidden")
                transcript = await page.inner_text("#transcript")
                results[code] = (on_screen, secrets_stayed_in_the_form(page, transcript))
                await context.close()
        return results

    results = asyncio.run(run())
    assert results == {code: (True, True) for code in LANGS}


def test_in_browser_mode_the_otp_sheet_comes_back_with_the_reason_and_a_resend_button(server):
    """The phone's OTP sheet, wired to a real practice form in its own Chromium as the server wires them: the
    sheet's code goes to the form's box, the form's verdict comes back as a reason, and Resend asks the form."""

    async def run():
        results = {}
        async with chromium() as browser:
            for code in LANGS:
                context, page = await open_phone(browser, server, code)
                strings = await page.evaluate(f"() => window.Udyam.strings[{json.dumps(code)}]")
                relays: asyncio.Queue = asyncio.Queue()
                inputs = []

                async def send(event, queue=relays):
                    if event["type"] == "portal_relay":
                        queue.put_nowait(event)

                driver = await open_form(browser, server, send)

                async def pump(phone=page, queue=relays):
                    while True:
                        event = await queue.get()
                        await phone.evaluate("(msg) => window.Udyam.ws.emit(msg)", event)

                def to_form(message, form=driver, seen=inputs):
                    seen.append(message)
                    asyncio.ensure_future(form.owner_input(message))

                await page.expose_function("__toForm", to_form)
                await page.evaluate("""() => {
                  window.__sent = [];
                  window.Udyam.ws.emit({ type: "portal_mode", mode: "browser" });
                  window.Udyam.ws.send = (msg) => {
                    window.__sent.push(msg);
                    if (msg.type === "portal_input" && (msg.kind === "otp" || msg.kind === "otp_resend")) window.__toForm(msg);
                    return true;
                  };
                }""")
                forwarding = asyncio.ensure_future(pump())

                async def type_in_sheet(value):
                    await page.wait_for_selector("#secure-sheet", state="visible")
                    await page.fill("#secure-input", value)
                    await page.click("#btn-secure-submit")

                await start_aadhaar_otp(driver)
                await page.wait_for_selector("#secure-sheet", state="visible")
                resend_label = await page.inner_text("#btn-otp-resend")
                await type_in_sheet(WRONG)
                await shown(page, "#otp-notice", strings["otpWrong"])
                await driver.page.clock.fast_forward("10:01")
                await type_in_sheet(RIGHT)
                await shown(page, "#otp-notice", strings["otpExpired"])
                await page.click("#btn-otp-resend")
                await shown(page, "#otp-notice", strings["otpResent"])
                await type_in_sheet(RIGHT)
                await driver.page.wait_for_selector("#aadhaar-ok:not([hidden])")
                await page.wait_for_selector("#secure-sheet", state="hidden")
                sent = await page.evaluate("window.__sent")
                transcript = await page.inner_text("#transcript")
                forwarding.cancel()
                with suppress(asyncio.CancelledError):
                    await forwarding
                await driver.close()
                await context.close()
                carried = [m for m in sent if WRONG in json.dumps(m) or RIGHT in json.dumps(m)]
                results[code] = (
                    resend_label == strings["otpResend"],
                    all(m["type"] == "portal_input" and m["kind"] == "otp" for m in carried) and len(carried) == 3,
                    {"type": "portal_input", "kind": "otp_resend", "box": "aadhaar"} in inputs,
                    not any(m.get("type") in ("secure_value", "portal_event") and "otp_rejected" in json.dumps(m)
                            for m in sent),
                    secrets_stayed_in_the_form(page, transcript),
                )
        return results

    results = asyncio.run(run())
    assert results == {code: (True, True, True, True, True) for code in LANGS}


def test_the_note_goes_when_the_form_closes_and_resend_is_one_press(server):
    """A refusal shown above a form that is then reopened or closed no longer applies; a second tap on the
    sheet's Resend before the form answers sends nothing more; a Resend during the Demo still shows the sheet."""

    async def run():
        async with chromium() as browser:
            context, page = await open_phone(browser, server, "ta", clock=True)
            strings = await page.evaluate("() => window.Udyam.strings.ta")
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.emit({ type: "portal_mode", mode: "browser" });
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
            }""")
            relay = "(data) => window.Udyam.ws.emit({ type: 'portal_relay', data })"
            await page.evaluate(relay, {"type": "otp_sent", "box": "final"})
            await page.evaluate(relay, {"type": "otp_rejected", "box": "final", "reason": "expired"})
            await shown(page, "#portal-otp-note", strings["otpExpired"])
            await shown(page, "#otp-notice", strings["otpExpired"])
            await page.fill("#secure-input", "4")
            notice_after_typing = await page.is_visible("#otp-notice")
            await page.click("#btn-otp-resend")
            await page.click("#btn-otp-resend", force=True)  # A second tap before the form answers.
            second_tap_blocked = await page.is_disabled("#btn-otp-resend")
            # The typed digits go and Send waits until the form answers, even if 6 digits are typed while waiting.
            send_waits = (await page.is_disabled("#btn-secure-submit"), await page.input_value("#secure-input"))
            await page.fill("#secure-input", "654321")
            send_waits_six = await page.is_disabled("#btn-secure-submit")
            await page.evaluate("(code) => window.Udyam.config.setLang(code, false)", "hi")  # The menu's own path.
            hindi = (await page.inner_text("#portal-otp-note"), await page.inner_text("#btn-otp-resend"))
            await page.evaluate(relay, {"type": "otp_sent", "box": "final", "resent": True, "ticket": "f2"})
            await shown(page, "#otp-notice", "आपके मोबाइल पर नया OTP भेजा गया है। नया OTP डालिए।")
            # Submit stays disabled while the 6 OTP boxes are empty; Resend is ready again.
            answered = (await page.is_disabled("#btn-secure-submit"), await page.is_enabled("#btn-otp-resend"))
            await page.evaluate("() => window.Udyam.ws.emit({ type: 'portal_mode', mode: 'browser' })")
            reopened = await page.is_hidden("#portal-otp-note")
            await page.evaluate(relay, {"type": "otp_rejected", "box": "final", "reason": "wrong"})
            await page.evaluate("() => window.Udyam.ws.emit({ type: 'portal_closed' })")
            closed = await page.is_hidden("#portal-otp-note")
            # The Demo types the Aadhaar code itself, so no sheet; a Resend the owner pressed on the form does.
            await page.evaluate("() => { window.Udyam.state.demo = true; }")
            await page.evaluate(relay, {"type": "otp_sent", "box": "aadhaar", "ticket": "a1"})
            demo_sheet = await page.is_visible("#secure-sheet")
            await page.evaluate(relay, {"type": "otp_sent", "box": "aadhaar", "resent": True, "ticket": "a2"})
            await shown(page, "#otp-notice", "आपके मोबाइल पर नया OTP भेजा गया है। नया OTP डालिए।")
            demo_sheet_ready = (await page.is_visible("#btn-otp-resend"), await page.is_disabled("#btn-secure-submit"))
            # A second Resend in the Demo: the open sheet rebinds to the fresh ticket and clears typed digits.
            await page.click("#btn-otp-resend")
            await page.fill("#secure-input", "555555")
            demo_waiting_six = await page.is_disabled("#btn-secure-submit")
            await page.evaluate(relay, {"type": "otp_sent", "box": "aadhaar", "resent": True, "ticket": "a3"})
            demo_again = (await page.input_value("#secure-input"), await page.is_disabled("#btn-secure-submit"))
            # A press that never left the phone (no connection) leaves Resend enabled.
            await page.evaluate("() => { window.Udyam.ws.send = () => false; }")
            await page.click("#btn-otp-resend")
            unsent = (await page.is_enabled("#btn-otp-resend"), await page.is_disabled("#btn-secure-submit"))
            # A form that never answers: 6 digits stay blocked while waiting, then Send enables on timeout.
            await page.evaluate("() => { window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; }; }")
            await page.click("#btn-otp-resend")
            await page.fill("#secure-input", "123456")
            held = (await page.is_disabled("#btn-otp-resend"), await page.is_disabled("#btn-secure-submit"))
            await page.clock.fast_forward(4100)
            await page.wait_for_function("() => !document.getElementById('btn-otp-resend').disabled", timeout=5000)
            back = await page.is_enabled("#btn-secure-submit")
            await page.click("#btn-secure-submit")
            sent_all = await page.evaluate("window.__sent")
            resends = [m for m in sent_all if m.get("kind") == "otp_resend"]
            otp_sent = [m for m in sent_all if m.get("kind") == "otp"]
            errors = page.errors
            await context.close()
        return (notice_after_typing, second_tap_blocked, send_waits, send_waits_six, hindi, answered, reopened, closed,
                demo_sheet, demo_sheet_ready, demo_waiting_six, demo_again, unsent, held, back, resends, otp_sent, errors)

    (notice_after_typing, second_tap_blocked, send_waits, send_waits_six, hindi, answered, reopened, closed,
     demo_sheet, demo_sheet_ready, demo_waiting_six, demo_again, unsent, held, back, resends, otp_sent, errors) = asyncio.run(run())
    assert not notice_after_typing and second_tap_blocked
    assert send_waits == (True, "") and send_waits_six
    assert answered == (True, True)
    assert hindi[0].startswith("इस OTP की समय-सीमा") and hindi[1] == "OTP फिर से भेजें (Resend OTP)"
    assert reopened and closed
    assert not demo_sheet and demo_sheet_ready == (True, True) and demo_waiting_six
    assert demo_again == ("", True)
    assert unsent == (True, True)
    assert held == (True, True) and back
    assert [m["box"] for m in resends] == ["final", "aadhaar", "aadhaar"]
    assert all(m == {"type": "portal_input", "kind": "otp_resend", "box": m["box"]} for m in resends)
    assert otp_sent == [{"type": "portal_input", "kind": "otp", "box": "aadhaar", "value": "123456", "ticket": "a3"}]
    assert errors == []


def test_every_otp_message_is_written_in_all_ten_languages():
    text = (WEB / "otp-retry.js").read_text()
    page = (WEB / "index.html").read_text()
    assert page.index('src="sheets.js"') < page.index('src="otp-retry.js"') < page.index('src="app.js"')
    blocks = dict(re.findall(r"^    (\w\w): \{\n(.*?)^    \}", text, flags=re.M | re.S))
    assert set(blocks) == set(LANGS)
    values = {code: dict(re.findall(r'(\w+): "([^"]+)"', block)) for code, block in blocks.items()}
    for code in LANGS:
        assert set(values[code]) == set(KEYS), code
        if code != "en":
            for key in ("otpWrong", "otpExpired", "otpShort", "otpResent"):
                assert values[code][key] != values["en"][key], (code, key)
            assert values[code]["otpResend"].endswith("(Resend OTP)"), code  # The form's own button, in English.


class ResendPage(FakePage):
    async def is_enabled(self, selector):
        return selector not in self.locked


def test_resend_presses_only_the_practice_forms_own_button_and_never_on_the_official_site():
    async def go():
        page = ResendPage()
        driver = driver_for(page)
        await driver.owner_input({"kind": "otp_resend", "box": "aadhaar"})
        await driver.owner_input({"kind": "otp_resend", "box": "final"})
        await driver.owner_input({"kind": "otp_resend", "box": "submit"})  # Not an OTP box.
        await driver.close()
        hidden = ResendPage(hidden=("#btn-resend-final-otp",), locked=("#btn-resend-otp",))
        closed_box = driver_for(hidden)
        await closed_box.owner_input({"kind": "otp_resend", "box": "final"})  # Its box is not open.
        await closed_box.owner_input({"kind": "otp_resend", "box": "aadhaar"})  # Already resending.
        await closed_box.close()
        official_page = FakePage()

        async def send(_event):
            return None

        official = OfficialDriver(official_page, FakeCdp(), send)
        await official.owner_input({"kind": "otp_resend", "box": "aadhaar"})
        await asyncio.sleep(0.05)
        queued = official.inputs.qsize()
        await official.close()
        return page.log, hidden.log, official_page.log, queued

    log, hidden_log, official_log, queued = asyncio.run(go())
    clicks = [entry[1] for entry in log if entry[0] == "click"]
    assert clicks == ["#btn-resend-otp", "#btn-resend-final-otp"]
    assert not [entry for entry in hidden_log if entry[0] == "click"]
    assert not [entry for entry in official_log if entry[0] == "click"] and queued == 0
