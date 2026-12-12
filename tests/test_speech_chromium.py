"""Streamed sentence playback in Chromium with a fake decoder and browser voice."""

import asyncio

from tests.test_browser_ui import phone, server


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
            await page.locator('[data-reply-id="f013-ok"] .replay-btn').click()
            await page.wait_for_function("() => window.__order.length === 6")
            assert await page.evaluate("() => window.__order.slice(3)") == [
                "clip3", "voice:Middle sentence here.", "clip4",
            ]
            await page.evaluate("() => { window.__synthMode = 'error'; }")
            await say_reply(page, "f013-missed")
            await page.wait_for_function("() => window.__order.length === 9")
            notice = await page.locator(".bubble-system").last.inner_text()
            bubble2 = await page.locator('[data-reply-id="f013-missed"] .bubble-text').inner_text()
            localized = await page.evaluate(
                "() => window.Udyam.i18n.LANGS.every((c) => window.Udyam.strings[c].audioPartial)")
            return (spoken, await page.evaluate("() => [...window.__order]"), bubble, notices_ok,
                    notice, bubble2, localized, page.errors)

    spoken, all_spoken, bubble, notices_ok, notice, bubble2, localized, errors = asyncio.run(run())
    # Clip, the one missing sentence in the browser voice, clip: in order, and the reply is never repeated whole.
    assert spoken == ["clip1", "voice:Middle sentence here.", "clip2"]
    assert all_spoken[6:] == ["clip5", "voice:Middle sentence here.", "clip6"]
    assert bubble == full and bubble2 == full  # The complete text is always in the bubble.
    assert notices_ok == 0  # Fully spoken by the fallback: no notice.
    assert "could not be read aloud" in notice  # Browser voice failed too: a clear notice, not a silent gap.
    assert localized  # The notice is translated in all ten UI languages.
    assert errors == []


def test_all_fallbacks_failing_show_one_notice_without_repeating_the_response(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate(AUDIO_FAKES)
            await page.evaluate("""() => {
                window.__synthMode = 'error';
                const emit = (msg) => window.Udyam.ws.emit({id: 'no-voice', lang: 'en', ...msg});
                emit({type: 'assistant_start'});
                emit({type: 'audio_fallback', seq: 0, text: 'One.'});
                emit({type: 'audio_fallback', seq: 1, text: 'Two.'});
                emit({type: 'assistant', audio: 'stream', text: 'One. Two.'});
                emit({type: 'audio_end'});
            }""")
            await page.wait_for_selector('.bubble-system', timeout=3000)
            assert await page.locator('.bubble-system').count() == 1
            assert await page.evaluate('window.__order') == ['voice:One.', 'voice:Two.']
            assert not page.errors

    asyncio.run(run())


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
