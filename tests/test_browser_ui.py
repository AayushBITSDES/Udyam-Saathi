"""The phone UI in a real Chromium: races and inputs that only a browser shows. Skipped unless Python
Playwright and a Chromium are installed (not in CI). Locally: pip install -r requirements-browser.txt &&
playwright install chromium (or set PORTAL_CHROMIUM)."""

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

