"""The phone UI in a real Chromium: races and inputs that only a browser shows. Skipped unless Python
Playwright and a Chromium are installed (CI installs both and fails on a skip). Locally:
pip install -r requirements-browser.txt && playwright install chromium (or set PORTAL_CHROMIUM)."""

import asyncio
import os
from contextlib import asynccontextmanager

import pytest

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
async def phone(server, init_script=""):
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


def test_browser_mode_otp_is_typed_in_the_app_and_goes_only_to_the_form(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
              window.Udyam.state.portalMode = "browser";
            }""")
            await page.evaluate("window.Udyam.portal.relay({ type: 'otp_sent', box: 'aadhaar' })")
            opened = await page.is_visible("#secure-sheet")
            await page.fill("#secure-input", "12345")
            await page.click("#btn-secure-submit")
            short = await page.is_visible("#secure-error")
            await page.fill("#secure-input", "654321")
            await page.click("#btn-secure-submit")
            closed = await page.is_hidden("#secure-sheet")
            await page.evaluate("window.Udyam.portal.relay({ type: 'otp_sent', box: 'final' })")
            await page.evaluate("window.Udyam.portal.relay({ type: 'submitted', urn: 'U', enterprise: 'E' })")
            closed_on_submit = await page.is_hidden("#secure-sheet")
            return opened, short, closed, closed_on_submit, await page.evaluate("window.__sent")

    opened, short, closed, closed_on_submit, sent = asyncio.run(run())
    assert opened and short and closed and closed_on_submit
    assert {"type": "portal_input", "kind": "otp", "box": "aadhaar", "value": "654321"} in sent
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
            await page.keyboard.insert_text("421 301")
            return aadhaar, await page.input_value("#secure-input")

    assert asyncio.run(run()) == ("234567891234", "421301")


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
            await frame.locator("#otp-box").wait_for(state="visible")
            hint_text = await frame.locator("#otp-box .note").inner_text()
            await frame.locator("#otp").fill("12345")
            await frame.locator("#btn-validate-otp").click()
            short_err = await frame.locator("#otp-error").inner_text()
            await frame.locator("#otp").fill("12ab56")
            await frame.locator("#btn-validate-otp").click()
            alpha_err = await frame.locator("#otp-error").inner_text()
            await frame.locator("#otp").fill("654321")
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
                await page.wait_for_function("Udyam.state.recording")
            await page.evaluate("Udyam.secure.openSecureSheet('aadhaar', '')")
            if permission_pending:
                await page.evaluate("window.__grant()")
            await page.wait_for_function("window.__track.readyState === 'ended'")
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


AUDIO_FAKES = """
() => {
  window.__order = [];
  window.__synthMode = "ok";
  let clip = 0;
  window.AudioContext = class {
    constructor() { this.currentTime = 0; this.destination = {}; this.state = "running"; }
    resume() { return Promise.resolve(); }
    decodeAudioData(_data, ok) { ok({ duration: 0.05, id: ++clip }); }
    createBufferSource() {
      return { buffer: null, connect() {},
               start() { window.__order.push("clip" + this.buffer.id); }, stop() {} };
    }
  };
  const synth = {
    paused: false, getVoices: () => [], resume() {}, cancel() {},
    speak(utter) {
      window.__order.push("voice:" + utter.text);
      setTimeout(() => {
        if (window.__synthMode === "ok") { if (utter.onend) utter.onend(); }
        else if (utter.onerror) utter.onerror();
      }, 2);
    }
  };
  Object.defineProperty(window, "speechSynthesis", { value: synth, configurable: true });
}
"""


def test_a_middle_sentence_audio_failure_is_spoken_in_place_or_noticed(server):
    full = "First sentence here. Middle sentence here. Third sentence here."

    async def say_reply(page, reply_id):
        emit = "(msg) => window.Udyam.ws.emit(msg)"
        await page.evaluate(emit, {"type": "assistant_start", "id": reply_id, "lang": "en"})
        await page.evaluate(emit, {"type": "audio_chunk", "id": reply_id, "seq": 0, "b64": "AAAA",
                                   "text": "First sentence here.", "lang": "en", "mime": "audio/mpeg"})
        await page.evaluate(emit, {"type": "audio_fallback", "id": reply_id, "seq": 1,
                                   "text": "Middle sentence here.", "lang": "en"})
        await page.evaluate(emit, {"type": "audio_chunk", "id": reply_id, "seq": 2, "b64": "AAAA",
                                   "text": "Third sentence here.", "lang": "en", "mime": "audio/mpeg"})
        await page.evaluate(emit, {"type": "assistant", "id": reply_id, "text": full, "lang": "en",
                                   "audio_b64": None, "audio": "stream"})
        await page.evaluate(emit, {"type": "audio_end", "id": reply_id})

    async def run():
        async with phone(server) as page:
            await page.evaluate(AUDIO_FAKES)
            await say_reply(page, "f013-ok")
            await page.wait_for_function("() => window.__order.length === 3")
            spoken = await page.evaluate("() => [...window.__order]")
            bubble = await page.locator('[data-reply-id="f013-ok"] .bubble-text').inner_text()
            notices_ok = await page.locator(".bubble-system").count()
            await page.evaluate("() => { window.__synthMode = 'error'; }")
            await say_reply(page, "f013-missed")
            await page.wait_for_function("() => window.__order.length === 6")
            notice = await page.locator(".bubble-system").last.inner_text()
            bubble2 = await page.locator('[data-reply-id="f013-missed"] .bubble-text').inner_text()
            localized = await page.evaluate(
                "() => window.Udyam.i18n.LANGS.every((c) => window.Udyam.strings[c].audioPartial)")
            return (spoken, await page.evaluate("() => [...window.__order]"), bubble, notices_ok,
                    notice, bubble2, localized, page.errors)

    spoken, all_spoken, bubble, notices_ok, notice, bubble2, localized, errors = asyncio.run(run())
    # Clip, the one missing sentence in the browser voice, clip: in order, and the reply is never repeated whole.
    assert spoken == ["clip1", "voice:Middle sentence here.", "clip2"]
    assert all_spoken[3:] == ["clip3", "voice:Middle sentence here.", "clip4"]
    assert bubble == full and bubble2 == full  # The complete text is always in the bubble.
    assert notices_ok == 0  # Fully spoken by the fallback: no notice.
    assert "could not be read aloud" in notice  # Browser voice failed too: a clear notice, not a silent gap.
    assert localized  # The notice is translated in all ten UI languages.
    assert errors == []


NO_WEB_AUDIO = """
window.__order = [];
Object.defineProperty(window, "AudioContext", { value: undefined, configurable: true });
Object.defineProperty(window, "webkitAudioContext", { value: undefined, configurable: true });
Object.defineProperty(window, "speechSynthesis", { value: {
  paused: false, getVoices: () => [], addEventListener() {}, resume() {}, cancel() {},
  speak(utter) {
    window.__order.push("voice:" + utter.text);
    setTimeout(() => { if (utter.onend) utter.onend(); }, 2);
  }
}, configurable: true });
"""


def test_without_web_audio_a_partial_failure_still_reads_every_sentence(server):
    full = "First sentence here. Middle sentence here. Third sentence here."

    async def run():
        async with phone(server, NO_WEB_AUDIO) as page:
            emit = "(msg) => window.Udyam.ws.emit(msg)"
            rid = "f013-noctx"
            await page.evaluate(emit, {"type": "assistant_start", "id": rid, "lang": "en"})
            await page.evaluate(emit, {"type": "audio_chunk", "id": rid, "seq": 0, "b64": "AAAA",
                                       "text": "First sentence here.", "lang": "en", "mime": "audio/mpeg"})
            await page.evaluate(emit, {"type": "audio_fallback", "id": rid, "seq": 1,
                                       "text": "Middle sentence here.", "lang": "en"})
            await page.evaluate(emit, {"type": "audio_chunk", "id": rid, "seq": 2, "b64": "AAAA",
                                       "text": "Third sentence here.", "lang": "en", "mime": "audio/mpeg"})
            await page.evaluate(emit, {"type": "assistant", "id": rid, "text": full, "lang": "en",
                                       "audio_b64": None, "audio": "stream"})
            await page.evaluate(emit, {"type": "audio_end", "id": rid})
            await page.wait_for_function("() => window.__order.length === 3")
            return (await page.evaluate("() => [...window.__order]"),
                    await page.locator(".bubble-system").count(), page.errors)

    order, notices, errors = asyncio.run(run())
    # No Web Audio for the clips either: the browser voice reads every sentence, in order, with no repeat.
    assert order == ["voice:First sentence here.", "voice:Middle sentence here.", "voice:Third sentence here."]
    assert notices == 0 and errors == []
