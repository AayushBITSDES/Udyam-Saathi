"""The phone UI in a real Chromium: races and inputs that only a browser shows. Skipped unless Python
Playwright and a Chromium are installed (CI installs both and fails on a skip). Locally:
pip install -r requirements-browser.txt && playwright install chromium (or set PORTAL_CHROMIUM)."""

import asyncio
import os
from contextlib import asynccontextmanager

import pytest

from tests.test_browser_portal_chromium import PAN_FIELDS, REST

# getUserMedia that waits for the test to grant it, like a permission prompt left open.
SLOW_MIC = """
window.__grant = null;
navigator.mediaDevices.getUserMedia = () => new Promise((resolve) => {
  window.__grant = () => {
    const ctx = new AudioContext();
    const osc = ctx.createOscillator();
    const out = ctx.createMediaStreamDestination();
    osc.connect(out);
    osc.start();
    window.__track = out.stream.getAudioTracks()[0];
    resolve(out.stream);
  };
});
"""


@asynccontextmanager
async def phone(server, init_script="", before=None):
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        try:
            browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except Exception as exc:
            pytest.skip(f"No Chromium: {type(exc).__name__}")
        page = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
        page.sent, page.errors = [], []
        page.on("pageerror", lambda exc: page.errors.append(str(exc)))
        page.on("websocket", lambda ws: ws.on("framesent", lambda payload: page.sent.append(payload)))
        if init_script:
            await page.add_init_script(init_script)
        if before is not None:  # Routes that must be in place before the page opens its socket.
            await before(page)
        await page.goto(server)
        await page.wait_for_function("() => window.Udyam && window.Udyam.state.ws && window.Udyam.state.ws.readyState === 1")
        if await page.locator("#btn-lang-proceed").is_visible():
            await page.click("#btn-lang-proceed")
        try:
            yield page
        finally:
            await browser.close()


def sent_types(page):
    return [message.split('"type":"', 1)[1].split('"', 1)[0] for message in page.sent if '"type":"' in message]


@pytest.fixture
def server(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return live_server


def test_turning_hands_free_off_while_the_mic_prompt_is_open_sends_no_audio(server):
    async def run():
        async with phone(server, SLOW_MIC) as page:
            await page.evaluate("Object.assign(window.Udyam.state.config, { live: true, llm: true })")
            await page.evaluate("void window.Udyam.live.start()")
            await page.evaluate("window.Udyam.live.stop()")
            await page.evaluate("window.__grant()")
            await asyncio.sleep(0.6)
            stale_track = await page.evaluate("window.__track.readyState")
            # The server starting listening late is answered with a stop.
            await page.evaluate("window.Udyam.live.onState({ on: true })")
            await asyncio.sleep(0.2)
            after_off = sent_types(page)
            # Turning it on again still asks the server to listen.
            await page.evaluate("void window.Udyam.live.start()")
            await page.evaluate("window.__grant()")
            await asyncio.sleep(0.4)
            return stale_track, after_off, sent_types(page), page.errors

    stale_track, after_off, sent, errors = asyncio.run(run())
    assert stale_track == "ended"
    assert "live_start" not in after_off and "live_audio" not in after_off
    assert after_off[-1] == "live_stop"
    assert "live_start" in sent[len(after_off):]
    assert errors == []


def test_config_arrival_turns_hands_free_on_and_the_first_tap_opens_the_mic(server):
    async def run():
        async with phone(server, SLOW_MIC) as page:
            # The path app.js takes when config arrives: state is filled, then live's hook runs. The tap on
            # the language screen came first and must not have used up the first-tap listener.
            await page.evaluate("""() => {
              Object.assign(Udyam.state.config, { live: true, llm: true });
              Udyam.live.configured();
            }""")
            wanted = await page.evaluate("Udyam.live.isWanted()")
            before_tap = sent_types(page)
            # Browsers open the mic only after a tap, so the first tap anywhere starts listening.
            await page.mouse.click(195, 400)
            await page.evaluate("window.__grant()")
            await asyncio.sleep(0.4)
            return wanted, before_tap, sent_types(page), page.errors

    wanted, before_tap, sent, errors = asyncio.run(run())
    assert wanted
    assert "live_start" not in before_tap
    assert "live_start" in sent
    assert errors == []


def test_after_a_live_otp_is_verified_the_chat_and_mic_come_back(server):
    async def run():
        async with phone(server) as page:
            emit = "(msg) => window.Udyam.ws.emit(msg)"
            await page.evaluate(emit, {"type": "portal_action", "action": "generate_otp"})
            await page.evaluate(emit, {"type": "show_tab", "tab": "portal"})
            await page.evaluate(emit, {"type": "show_tab", "tab": "chat"})  # Held: the OTP box is still open.
            held = await page.evaluate("window.Udyam.state.activeTab")
            await page.evaluate("window.Udyam.portal.relay({ type: 'otp_verified' })")
            return held, await page.evaluate("window.Udyam.state.activeTab"), await page.is_visible("#btn-mic")

    held, after, mic = asyncio.run(run())
    assert held == "portal" and after == "chat" and mic


def test_iframe_otp_sheets_keep_both_codes_off_the_wire_and_only_the_owner_submits(server):
    async def run():
        async with phone(server) as page:
            await page.emulate_media(reduced_motion="reduce")
            emit = "(msg) => Udyam.ws.emit(msg)"
            for name, value in [("aadhaar", "234567890124"), ("name", "Sunita Devi")]:
                await page.evaluate(emit, {"type": "portal_fill", "name": name, "value": value,
                                           "revision": f"r-{name}"})
            await page.evaluate(emit, {"type": "portal_action", "action": "generate_otp"})
            await page.wait_for_selector("#secure-sheet", state="visible")
            assert await page.get_attribute("#tab-chat", "aria-selected") == "true"
            await page.evaluate('Udyam.portal.sendIframeOtp("aadhaar", 0, "111111")')
            await page.wait_for_selector("#toast-bar:visible")
            form = next(frame for frame in page.frames if "/portal/" in frame.url)
            assert not await form.evaluate("otpVerified")
            await page.fill("#secure-input", "482913")
            await page.click("#btn-secure-submit")
            await form.wait_for_function("() => otpVerified")
            assert await page.is_hidden("#secure-sheet")
            assert await form.input_value("#otp") == ""

            for name, value in PAN_FIELDS + REST:
                await page.evaluate(emit, {"type": "portal_fill", "name": name, "value": value})
            await page.evaluate(emit, {"type": "portal_action", "action": "validate_pan"})
            await page.evaluate(emit, {"type": "portal_action", "action": "add_plant"})
            await form.wait_for_function('!document.getElementById("btn-submit").disabled')
            async def confirm_final():
                await page.click("#tab-portal")  # Reviewing and initiating Submit are the owner's actions.
                await form.click("#btn-submit")
                await form.click("#confirm-ok")
                await form.wait_for_function('document.getElementById("confirm-text").textContent.includes("final OTP")')
                assert await form.is_hidden("#final-otp-box")
                await form.click("#confirm-ok")
                await page.wait_for_selector("#secure-sheet", state="visible")
                assert await page.get_attribute("#tab-chat", "aria-selected") == "true"

            await confirm_final()
            old_ticket = await form.evaluate("otpChallenge.ticket")
            await page.fill("#secure-input", "907153")
            await page.evaluate('document.getElementById("secure-form").requestSubmit()')
            await page.evaluate('document.getElementById("btn-secure-submit").click()')
            assert await page.is_visible("#secure-sheet")
            assert not await form.evaluate("submitting || certIssued")

            await page.evaluate(emit, {"type": "portal_fill", "name": "business_name", "value": "New Enterprise"})
            await page.wait_for_selector("#secure-sheet", state="hidden")
            assert await form.is_hidden("#final-otp-box")
            assert "The form changed" in await page.text_content("#toast-bar")
            assert not await form.evaluate("certIssued")

            await confirm_final()
            await page.evaluate('(ticket) => Udyam.portal.sendIframeOtp("final", ticket, "811991")', old_ticket)
            await page.wait_for_function('document.getElementById("toast-bar").textContent.includes("did not reach")')
            assert not await form.evaluate("submitting || certIssued")
            await page.fill("#secure-input", "907153")
            await page.press("#secure-input", "Enter")
            await form.wait_for_function("() => certIssued")
            assert "NEW ENTERPRISE" in await form.locator("#certificate").inner_text()
            assert await form.input_value("#final-otp") == ""
            assert await page.is_hidden("#secure-sheet")
            assert not any(any(code in payload for code in ("482913", "907153", "811991"))
                           for payload in page.sent if isinstance(payload, str))
            assert any('"event":"otp_verified"' in payload for payload in page.sent if isinstance(payload, str))
            assert page.errors == []

    asyncio.run(run())


def test_browser_mode_otp_is_typed_in_the_app_and_goes_only_to_the_form(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
              window.Udyam.state.portalMode = "browser";
            }""")
            await page.evaluate("window.Udyam.portal.relay({ type: 'otp_sent', box: 'aadhaar', ticket: 't-1' })")
            opened = await page.is_visible("#secure-sheet")
            boxes = page.locator("#secure-boxes .box-digit")
            box_count = await boxes.count()
            await page.fill("#secure-input", "12345")
            short_disabled = await page.is_disabled("#btn-secure-submit")
            await boxes.nth(5).fill("6")
            enabled_after_six = not await page.is_disabled("#btn-secure-submit")
            await page.click("#btn-secure-submit")
            closed = await page.is_hidden("#secure-sheet")
            await page.evaluate("window.Udyam.portal.relay({ type: 'otp_sent', box: 'final', ticket: 't-2' })")
            await page.evaluate("window.Udyam.portal.relay({ type: 'submitted', urn: 'U', enterprise: 'E' })")
            closed_on_submit = await page.is_hidden("#secure-sheet")
            return opened, box_count, short_disabled, enabled_after_six, closed, closed_on_submit, await page.evaluate("window.__sent")

    opened, box_count, short_disabled, enabled_after_six, closed, closed_on_submit, sent = asyncio.run(run())
    assert opened and box_count == 6 and short_disabled and enabled_after_six and closed and closed_on_submit
    assert {"type": "portal_input", "kind": "otp", "box": "aadhaar", "ticket": "t-1", "value": "123456"} in sent
    assert not any(msg.get("type") == "secure_value" for msg in sent)  # Never the AI's secure path.



def test_the_official_sites_otp_opens_the_sheet_and_a_miss_is_shown(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
              window.Udyam.state.portalMode = "browser";
            }""")
            await page.evaluate("window.Udyam.portal.relay({ type: 'otp_sent' })")  # The official watcher: no box.
            opened = await page.is_visible("#secure-sheet")
            await page.fill("#secure-input", "654321")
            await page.click("#btn-secure-submit")
            await page.evaluate("window.Udyam.portal.relay({ type: 'otp_unplaced' })")
            toast = await page.text_content("#toast-bar")
            return opened, toast, await page.evaluate("window.__sent"), page.errors

    opened, toast, sent, errors = asyncio.run(run())
    assert opened
    assert {"type": "portal_input", "kind": "otp", "box": "aadhaar", "value": "654321"} in sent
    assert "did not reach the form" in toast
    assert not errors


def test_pasting_numbers_in_their_printed_format_keeps_every_digit(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("window.Udyam.secure.openSecureSheet('aadhaar', 'Aadhaar?')")
            await page.focus("#secure-input")
            await page.keyboard.insert_text("2345 6789 1234")
            aadhaar = await page.input_value("#secure-input")
            await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            box = {"id": "p1", "name": "pin", "kind": "pin", "prompt": "PIN?", "options": [], "lang": "en"}
            await page.evaluate("(box) => window.Udyam.inputSheet.open(box)", box)
            await page.focus("#secure-input")
            await page.keyboard.insert_text("४२१ ३०१")
            pin = await page.input_value("#secure-input")
            await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            box.update(id="m1", name="mobile", kind="mobile", prompt="Mobile?")
            await page.evaluate("(box) => window.Udyam.inputSheet.open(box)", box)
            await page.focus("#secure-input")
            await page.keyboard.insert_text("+૯૧ ૯૮૨૫૦૧૨૩૪૫")
            return aadhaar, pin, await page.input_value("#secure-input")

    assert asyncio.run(run()) == ("234567891234", "421301", "9825012345")


def test_a_photo_shows_read_only_for_its_own_upload_and_offers_a_retry(server):
    webp = """async () => {
      const canvas = document.createElement("canvas");
      canvas.width = 40; canvas.height = 30;
      canvas.getContext("2d").fillRect(0, 0, 40, 30);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/webp"));
      window.Udyam.state.pendingDocFile = new File([blob], "pan.webp", { type: "image/webp" });
      await window.Udyam.docs.submitDocument("pan");
    }"""

    async def run():
        async with phone(server) as page:
            # A chip waiting on upload "u1": an unrelated reply, or another upload being read, leaves it alone.
            await page.evaluate("window.Udyam.docs.showReading('aadhaar', 'u1')")
            await page.evaluate("window.Udyam.ws.emit({ type: 'assistant', id: 'r1', text: 'Hi', lang: 'en' })")
            await page.evaluate("window.Udyam.ws.emit({ type: 'document_read', id: 'other' })")
            waiting = await page.locator(".doc-reading-row[data-doc-id='u1']").get_attribute("class")
            await page.evaluate("window.Udyam.ws.emit({ type: 'document_read', id: 'u1' })")
            read = await page.locator(".doc-reading-row[data-doc-id='u1']").get_attribute("class")
            # A real WebP upload: no Sarvam key here, so the server answers it with an error and a retry shows.
            await page.evaluate(webp)
            sent = next(message for message in page.sent if '"type":"document"' in message)
            await page.wait_for_selector(".doc-reading-row.is-failed .doc-retry")
            return waiting, read, sent, await page.locator(".doc-reading-row.is-failed").inner_text()

    waiting, read, sent, failed = asyncio.run(run())
    assert "is-done" not in waiting and "is-failed" not in waiting and "is-done" in read
    assert '"mime":"image/jpeg"' in sent  # WebP was redrawn as JPEG before upload.
    assert "Couldn't read the photo" in failed and "Try again" in failed


def test_language_picker_updates_whole_ui_immediately_and_after_proceed(server):
    async def run():
        playwright = pytest.importorskip("playwright.async_api")
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            page = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            await page.goto(server)
            await page.wait_for_selector("#lang-grid .lang-card")
            strings = await page.evaluate("() => window.Udyam.strings")
            langs = await page.evaluate("() => window.Udyam.i18n.LANGS")
            titles = set()
            for code in langs:
                if await page.locator("#phone").get_attribute("data-screen") != "picker":
                    await page.click("#btn-menu")
                    await page.click("#btn-lang")
                await page.click(f'#lang-grid .lang-card[data-code="{code}"]')
                picker_title = (await page.locator(".picker-title").inner_text()).strip()
                picker_sub = (await page.locator(".picker-sub").inner_text()).strip()
                assert picker_title == strings[code]["pickerTitle"]
                assert picker_sub == strings[code]["pickerSub"]
                titles.add(picker_title)
                await page.click("#btn-lang-proceed")
                await page.wait_for_function("() => document.getElementById('phone').dataset.screen === 'chat'")
                assert (await page.locator(".welcome-hello").inner_text()).strip() == strings[code]["welcomeHello"]
                assert (await page.locator("#btn-demo-hero").inner_text()).strip() == strings[code]["watchDemo"]
                assert (await page.locator("#dock-idle").inner_text()).strip() == strings[code]["pressMic"]
                assert await page.locator("#text-input").get_attribute("placeholder") == strings[code]["typePlaceholder"]
            await browser.close()
            return titles, errors

    titles, errors = asyncio.run(run())
    assert len(titles) == 10
    assert errors == []


def test_choice_options_render_inline_and_filter_long_lists(server):
    def choice_box(box_id, count):
        opts = [{"value": f"Option {i}", "label": f"Option {i}"} for i in range(1, count + 1)]
        return {"type": "input_box", "id": box_id, "name": "organisation_type", "kind": "choice",
                "prompt": "Choose one", "options": opts, "lang": "en"}

    async def run():
        async with phone(server) as page:
            # <=3 options render as pill buttons without a list card or filter.
            await page.evaluate("(box) => window.Udyam.ws.emit(box)", choice_box("b3", 3))
            pills = await page.locator(".choice-row[data-box='b3'] .choice-btn").count()
            pill_card = await page.locator(".choice-row[data-box='b3'] .choice-card").count()

            # 4..12 options render directly inside .choice-card with no "Choose ▾" chip or filter.
            await page.evaluate("(box) => window.Udyam.ws.emit(box)", choice_box("b5", 5))
            mid_items = await page.locator(".choice-row[data-box='b5'] .choice-item").count()
            mid_filter = await page.locator(".choice-row[data-box='b5'] .choice-filter").count()
            mid_choose = await page.locator(".choice-row[data-box='b5'] .choice-open").count()
            await page.click(".choice-row[data-box='b5'] .choice-item:nth-child(2)")
            chosen_cls = await page.locator(".choice-row[data-box='b5'] .choice-item:nth-child(2)").get_attribute("class")
            other_disabled = await page.locator(".choice-row[data-box='b5'] .choice-item:nth-child(1)").is_disabled()

            # >12 options render inside .choice-card with a filter box on top.
            await page.evaluate("(box) => window.Udyam.ws.emit(box)", choice_box("b30", 30))
            long_items = await page.locator(".choice-row[data-box='b30'] .choice-item").count()
            await page.fill(".choice-row[data-box='b30'] .choice-filter", "Option 29")
            visible_after = await page.locator(".choice-row[data-box='b30'] .choice-item:visible").count()
            await page.click(".choice-row[data-box='b30'] .choice-item:visible")
            filter_disabled = await page.locator(".choice-row[data-box='b30'] .choice-filter").is_disabled()
            return (pills, pill_card, mid_items, mid_filter, mid_choose, chosen_cls, other_disabled,
                    long_items, visible_after, filter_disabled, page.errors)

    res = asyncio.run(run())
    assert res[:5] == (3, 0, 5, 0, 0)
    assert "is-chosen" in res[5] and res[6] is True
    assert res[7:10] == (30, 1, True)
    assert res[10] == []


def test_portal_accepts_any_six_digit_otp_and_clock_is_24_hour(server):
    clock_stub = """
    const OrigDate = Date;
    window.__fakeHour = 18;
    window.__fakeMinute = 17;
    window.Date = class extends OrigDate {
      getHours() { return window.__fakeHour; }
      getMinutes() { return window.__fakeMinute; }
    };
    """

    async def run():
        async with phone(server, clock_stub) as page:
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
            hint_text = await frame.locator("#otp-box .note").inner_text()
            await frame.locator("#otp").fill("12345")
            await frame.locator("#btn-validate-otp").click()
            short_err = await frame.locator("#otp-error").inner_text()
            await frame.locator("#otp").fill("12ab56")
            await frame.locator("#btn-validate-otp").click()
            alpha_err = await frame.locator("#otp-error").inner_text()
            await frame.locator("#otp").fill("৬৫৪৩২১")
            await frame.locator("#btn-validate-otp").click()
            await frame.locator("#sec-pan").wait_for(state="visible")

            await page.evaluate("window.Udyam.ws.emit({ type: 'portal_mode', mode: 'browser', window: true })")
            clock_1817 = await page.locator("#phone-clock").inner_text()
            return clock_1817, hint_text, short_err, alpha_err, page.errors

    clock_1817, hint_text, short_err, alpha_err, errors = asyncio.run(run())
    assert clock_1817 == "18:17"
    assert "any 6 digits work" in hint_text
    assert short_err == "Invalid OTP. Please enter the correct OTP."
    assert alpha_err == "Invalid OTP. Please enter the correct OTP."
    assert errors == []

def test_destination_is_visible_before_inputs_unlock(server):
    async def run():
        async with phone(server) as page:
            emit = "(msg) => Udyam.ws.emit(msg)"
            for mode, target in [("browser", "official"), ("iframe", "practice")]:
                await page.evaluate(emit, {"type": "hello", "config": {"official": True}})
                assert await page.locator("#pane-chat").evaluate("el => el.inert")
                mode_event = {"type": "portal_mode", "mode": mode, "target": target}
                if target == "official":
                    await page.evaluate(emit, mode_event)
                    assert await page.locator("#pane-chat").evaluate("el => el.inert")
                    mode_event["hostname"] = "registration.example"
                await page.evaluate(emit, mode_event)
                if target == "official":
                    assert await page.locator("#official-portal-title").text_content() == "registration.example"
                    assert await page.locator("#pane-portal").get_attribute("aria-label") == "registration.example"
                assert not await page.locator("#pane-chat").evaluate("el => el.inert")
                notice = page.locator("#portal-destination")
                assert await notice.is_visible()
                assert ("registration.example" if target == "official" else "practice") in await notice.inner_text()
            assert await page.locator("#official-portal-title").is_hidden()
            assert await page.locator("#portal-title").evaluate("el => !el.hidden")

    asyncio.run(run())

@pytest.mark.parametrize("permission_pending", [False, True])
def test_private_entry_discards_media_capture(server, permission_pending):
    async def run():
        async with phone(server, SLOW_MIC) as page:
            await page.evaluate("Udyam.state.config.sarvam = true; Udyam.recorder.toggleMic()")
            if not permission_pending:
                await page.evaluate("window.__grant()")
                await page.wait_for_function("() => Udyam.state.recording")
            await page.evaluate("Udyam.secure.openSecureSheet('aadhaar', '')")
            if permission_pending:
                await page.evaluate("window.__grant()")
            await page.wait_for_function("() => window.__track.readyState === 'ended'")
            assert not await page.evaluate("Udyam.state.recording")
            assert "audio" not in sent_types(page)

    asyncio.run(run())


def test_entering_portal_discards_browser_transcript(server):
    recognition = """
    window.SpeechRecognition = class extends EventTarget {
      start() { window.__speech = this; }
      abort() { window.__aborted = true; }
    };
    """

    async def run():
        async with phone(server, recognition) as page:
            await page.evaluate("Udyam.state.config.sarvam = false; Udyam.recorder.toggleMic()")
            await page.evaluate("""() => {
                const result = Object.assign(new Event("result"), {results: [[{transcript: "test speech"}]]});
                window.__speech.dispatchEvent(result);
                Udyam.portal.switchTab("portal");
                window.__speech.dispatchEvent(result);
                window.__speech.dispatchEvent(new Event("end"));
            }""")
            assert await page.evaluate("window.__aborted === true && !Udyam.state.recording")
            assert "user_text" not in sent_types(page)

    asyncio.run(run())


def test_portal_closed_shows_reopen_button_and_sends_portal_reopen(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
            }""")
            await page.evaluate("window.Udyam.ws.emit({ type: 'portal_closed' })")
            notice = await page.locator(".portal-closed-text").inner_text()
            btn = page.locator(".portal-reopen-btn")
            btn_text = await btn.inner_text()
            await btn.click()
            disabled_on_click = await btn.is_disabled()
            await page.evaluate("window.Udyam.ws.emit({ type: 'portal_mode', mode: 'browser', window: true })")
            strings = await page.evaluate("() => window.Udyam.strings")
            langs = await page.evaluate("() => window.Udyam.i18n.LANGS")
            all_ten = all(strings[c].get("portalClosedNotice") and strings[c].get("reopenForm") for c in langs)
            return notice, btn_text, disabled_on_click, all_ten, await page.evaluate("window.__sent"), page.errors

    notice, btn_text, disabled_on_click, all_ten, sent, errors = asyncio.run(run())
    assert "closed" in notice.lower() and btn_text == "Reopen form"
    assert disabled_on_click and all_ten
    assert {"type": "portal_reopen"} in sent
    assert errors == []

def test_a_fallback_from_the_official_site_names_the_practice_form_again(server):
    async def run():
        async with phone(server) as page:
            label = """() => ({
              title: document.querySelector(".browser-url").innerText.trim(),
              pane: document.getElementById("pane-portal").getAttribute("aria-label"),
              box: document.querySelector(".portal-view").getAttribute("aria-label"),
            })"""
            await page.evaluate("window.Udyam.portal.switchTab('portal')")  # innerText reads only what shows.
            official_mode = "window.Udyam.portalView.setMode('browser', 'official', false, 'udyamregistration.gov.in')"
            await page.evaluate(official_mode)
            official = await page.evaluate(label)
            await page.evaluate("window.Udyam.portalView.setMode('iframe', 'practice', false)")
            practice = await page.evaluate(label)
            await page.evaluate(official_mode)
            await page.evaluate("window.Udyam.ui.applyLang('hi')")  # A language change keeps the official name.
            official_hi = await page.evaluate(label)
            return official, practice, official_hi, page.errors

    official, practice, official_hi, errors = asyncio.run(run())
    assert official == {"title": "udyamregistration.gov.in", "pane": "udyamregistration.gov.in",
                        "box": "udyamregistration.gov.in"}
    assert "practice form" in practice["title"] and "gov.in" not in practice["title"]
    assert practice["pane"] == "Udyam practice portal"
    assert official_hi == official
    assert not errors


def test_reopen_form_can_be_pressed_while_the_destination_is_locked(server):
    async def run():
        async with phone(server) as page:
            emit = "(msg) => Udyam.ws.emit(msg)"
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
            }""")
            await page.evaluate(emit, {"type": "hello", "config": {"official": True}})
            mode = {"type": "portal_mode", "mode": "browser", "target": "official", "hostname": "registration.example"}
            await page.evaluate(emit, mode)
            await page.evaluate(emit, {**mode, "hostname": None})  # The page left the form: input locks.
            await page.evaluate("Udyam.portal.switchTab('portal')")
            await page.evaluate(emit, {"type": "portal_closed"})
            locked = await page.locator("#pane-chat").evaluate("el => el.inert")
            await page.click("#btn-portal-reopen", timeout=3000)
            pressed = await page.is_disabled("#btn-portal-reopen")
            await page.evaluate(emit, {"type": "portal_closed"})  # The server could not queue it: press again.
            retry = await page.is_enabled("#btn-portal-reopen")
            await page.evaluate(emit, mode)
            hidden = await page.is_hidden("#portal-closed")
            return locked and pressed and retry, await page.evaluate("window.__sent"), hidden, page.errors

    locked, sent, hidden_after, errors = asyncio.run(run())
    assert locked  # Registration input stays locked; the recovery action is outside it.
    assert {"type": "portal_reopen"} in sent
    assert hidden_after and errors == []


def test_a_refused_demo_request_leaves_the_phone_out_of_demo_mode(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("Udyam.state.ws.send = () => {}")  # The request goes nowhere.
            await page.evaluate("Udyam.ws.startDemo()")
            before = await page.evaluate("Udyam.state.demo")
            await page.evaluate("Udyam.ws.emit({type: 'error', message: 'Aadhaar is already verified.'})")
            refused = await page.evaluate("Udyam.state.demo")
            await page.evaluate("Udyam.ws.emit({type: 'demo_state', state: 'running'})")
            return before, refused, await page.evaluate("Udyam.state.demo"), page.errors

    before, refused, started, errors = asyncio.run(run())
    assert not before and not refused  # Nothing changes until the server says the Demo runs.
    assert started and errors == []


def test_live_player_excludes_stream_stalls_and_retires_finished_replies(server):
    # Deterministic Web Audio clock so we can queue 1 s, stall 2 s, queue 1 s, and cut 100 ms in.
    FAKE_AUDIO = """
    window.__audioTime = 0;
    window.__sources = [];
    window.AudioContext = window.webkitAudioContext = function () {
      const ctx = {
        get currentTime() { return window.__audioTime; },
        state: "running",
        destination: {},
        resume: () => Promise.resolve(),
        createGain: () => ({ connect: () => {}, gain: { setTargetAtTime: () => {} } }),
        createBuffer: (ch, len, rate) => ({
          duration: len / rate,
          copyToChannel: () => {}
        }),
        createBufferSource: () => {
          const src = {
            buffer: null,
            onended: null,
            connect: () => {},
            start: () => {},
            stop: () => {}
          };
          window.__sources.push(src);
          return src;
        }
      };
      return ctx;
    };
    """

    async def run():
        async with phone(server, FAKE_AUDIO) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.state.ws.send = (raw) => { window.__sent.push(JSON.parse(raw)); };
              const pcm1s = btoa(String.fromCharCode(...new Uint8Array(24000 * 2)));
              // Finished reply: must retire after done + onended so stop() never reports it later.
              Udyam.livePlayer.push("old-ack", 0, pcm1s, 24000);
              Udyam.livePlayer.done("old-ack");
              window.__sources.shift().onended();

              // Active reply: 1 s at t=0.05..1.05, then a 2 s stall until t=3.05, then 1 s at t=3.10..4.10.
              Udyam.livePlayer.push("r1", 0, pcm1s, 24000);
              window.__audioTime = 3.05;
              Udyam.livePlayer.push("r1", 1, pcm1s, 24000);
              // Interrupt 100 ms into the second buffer (3.10 + 0.10 = 3.20).
              window.__audioTime = 3.20;
              Udyam.livePlayer.clear("r1");
              Udyam.livePlayer.stop();
            }""")
            return await page.evaluate("window.__sent"), page.errors

    sent, errors = asyncio.run(run())
    played = [m for m in sent if m.get("type") == "live_played"]
    assert played == [{"type": "live_played", "id": "r1", "ms": 1100}]
    assert errors == []


def test_portal_adds_every_activity_in_a_nic_fill_main_first_ahead_of_owner_rows(server):
    async def run():
        playwright = pytest.importorskip("playwright.async_api")
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            page = await browser.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            await page.goto(server.rstrip("/") + "/portal/")
            post = "(value) => window.postMessage({ type: 'fill', name: 'nic_code', value }, location.origin)"
            rows = "() => document.querySelectorAll('#nic-list tr').length"
            # The owner adds one by hand first (its step is not shown yet, so not with a real click).
            await page.wait_for_function("() => Object.keys(nicLists().codes).length > 0")
            await page.evaluate("() => { pickNic('47110', ''); addNicRow('owner'); }")
            await page.evaluate(post, "95120 | 47414")
            await page.wait_for_function(f"() => ({rows})() === 3", timeout=15000)
            both = await page.eval_on_selector_all("#nic-list tr", "rows => rows.map(r => r.textContent)")
            main = await page.get_attribute("#f-nic_code", "data-raw")
            await page.evaluate(post, "56210")  # A new fill replaces the activities filled before.
            await page.wait_for_function(
                f"() => ({rows})() === 2 && document.querySelector('#f-nic_code').dataset.raw.startsWith('56210')",
                timeout=15000)
            await browser.close()
            return both, main, errors

    both, main, errors = asyncio.run(run())
    assert "95120" in both[0] and "47414" in both[1] and "47110" in both[2]
    assert main.startswith("95120")
def test_ifsc_keeps_typing_but_only_offers_a_photo_when_reading_is_available(server):
    def ifsc_box(box_id):
        return {"type": "input_box", "id": box_id, "name": "ifsc", "kind": "ifsc",
                "prompt": "IFSC?", "options": [], "lang": "en"}

    async def run():
        async with phone(server) as page:
            emit = "(box) => window.Udyam.ws.emit(box)"
            # Without photo reading (no Sarvam key) the passbook photo is not offered; typing always is.
            await page.evaluate("window.Udyam.state.config.sarvam = false")
            await page.evaluate(emit, ifsc_box("ifsc-no-photo"))
            no_photo = await page.locator(".choice-row[data-box='ifsc-no-photo'] .choice-btn").all_inner_texts()
            await page.locator(".choice-row[data-box='ifsc-no-photo'] .choice-btn").click()
            typed_open = await page.is_visible("#secure-sheet")
            typed_title = await page.locator("#secure-title").inner_text()
            await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            # With photo reading available both ways show.
            await page.evaluate("window.Udyam.state.config.sarvam = true")
            await page.evaluate(emit, ifsc_box("ifsc-photo"))
            with_photo = await page.locator(".choice-row[data-box='ifsc-photo'] .choice-btn").all_inner_texts()
            return no_photo, with_photo, typed_open, typed_title, page.errors

    no_photo, with_photo, typed_open, typed_title, errors = asyncio.run(run())
    assert any("Type IFSC" in text for text in no_photo)
    assert not any("photo" in text.lower() for text in no_photo)
    assert typed_open and typed_title == "Enter the IFSC"  # Typing still opens the checked sheet.
    assert any("Passbook or cheque photo" in text for text in with_photo)
    assert any("Type IFSC" in text for text in with_photo)
    assert errors == []


def test_shared_secure_input_is_named_by_its_visible_translated_title(server):
    async def named(page):
        title = await page.locator("#secure-title").inner_text()
        label = await page.locator("#secure-input").get_attribute("aria-label")
        by_label = page.get_by_role("textbox", name=title, exact=True)
        count = await by_label.count()
        found_id = await by_label.first.get_attribute("id") if count else None
        return title, label, count, found_id

    async def run():
        async with phone(server) as page:
            results = []
            # The OTP sheet types into six digit boxes, each with its own label, so it is not checked here.
            for kind in ("aadhaar", "pan", "bank_account"):
                await page.evaluate("(k) => window.Udyam.secure.openSecureSheet(k, '')", kind)
                results.append((kind, *(await named(page))))
                await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            for name in ("mobile", "pin", "email", "ifsc"):
                box = {"id": f"checked-{name}", "name": name, "kind": name,
                       "prompt": "?", "options": [], "lang": "en"}
                await page.evaluate("(b) => window.Udyam.inputSheet.open(b)", box)
                results.append((name, *(await named(page))))
                await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            # The name follows the visible title into the owner's language, not a fixed English label.
            await page.evaluate("window.Udyam.state.lang = 'hi'; window.Udyam.secure.openSecureSheet('aadhaar', '')")
            hindi = await named(page)
            return results, hindi, page.errors

    results, hindi, errors = asyncio.run(run())
    for kind, title, label, count, found_id in results:
        assert title and label == title, kind
        assert count == 1 and found_id == "secure-input", kind  # Playwright finds it by that name.
    assert hindi[1] == hindi[0] and hindi[0] != results[0][1]  # Hindi title, Hindi accessible name.
    assert hindi[2] == 1 and hindi[3] == "secure-input"
    assert errors == []
