"""Browser socket resilience in a real Chromium, driven by a fake WebSocket: a 4429 busy close after
transport open must keep backing off until the server's hello, and hands-free mic frames must be
dropped (not queued) while the socket is congested. Skipped unless Playwright and a Chromium are
installed (or PORTAL_CHROMIUM is set), like test_browser_ui.py."""

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager

import pytest

# A stand-in WebSocket the test opens, messages and closes by hand (__open/__message/__close),
# with a bufferedAmount it can raise to simulate a slow link. Also captures the live worklet node
# and its media source, so frames can be fed straight to live.js and the real mic can be detached.
FAKE_SOCKET = """
window.__sockets = [];
class FakeWebSocket {
  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.bufferedAmount = 0;
    this.sent = [];
    this._listeners = {};
    window.__sockets.push(this);
  }
  addEventListener(type, fn) { (this._listeners[type] = this._listeners[type] || []).push(fn); }
  removeEventListener() {}
  send(data) { this.sent.push(String(data)); }
  close(code) { this.__close(code || 1000); }
  _fire(type, event) { (this._listeners[type] || []).slice().forEach((fn) => fn(event || {})); }
  __open() { this.readyState = 1; this._fire("open", {}); }
  __message(obj) { this._fire("message", { data: typeof obj === "string" ? obj : JSON.stringify(obj) }); }
  __close(code) { this.readyState = 3; this._fire("close", { code }); }
}
FakeWebSocket.CONNECTING = 0;
FakeWebSocket.OPEN = 1;
FakeWebSocket.CLOSING = 2;
FakeWebSocket.CLOSED = 3;
window.WebSocket = FakeWebSocket;

window.__worklets = [];
if (window.AudioWorkletNode) {
  const RealNode = window.AudioWorkletNode;
  window.AudioWorkletNode = class extends RealNode {
    constructor(...args) { super(...args); window.__worklets.push(this); }
  };
}
window.__mediaSources = [];
try {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (Ctx && Ctx.prototype.createMediaStreamSource) {
    const orig = Ctx.prototype.createMediaStreamSource;
    Ctx.prototype.createMediaStreamSource = function (...args) {
      const src = orig.apply(this, args);
      window.__mediaSources.push(src);
      return src;
    };
  }
} catch (_) {}
"""

# getUserMedia that waits for the test to grant it, like SLOW_MIC in test_browser_ui.py.
SLOW_MIC = """
window.__grant = null;
navigator.mediaDevices.getUserMedia = () => new Promise((resolve) => {
  window.__grant = () => {
    const ctx = new AudioContext();
    const osc = ctx.createOscillator();
    const out = ctx.createMediaStreamDestination();
    osc.connect(out);
    osc.start();
    resolve(out.stream);
  };
});
"""

HELLO = {
    "type": "hello",
    "config": {"llm": True, "sarvam": True, "live": True, "model": "", "portal": "iframe", "official": False, "demo": True},
}


@asynccontextmanager
async def fake_phone(server, init_script=""):
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        try:
            browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except Exception as exc:
            pytest.skip(f"No Chromium: {type(exc).__name__}")
        page = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
        page.errors = []
        page.on("pageerror", lambda exc: page.errors.append(str(exc)))
        await page.add_init_script(FAKE_SOCKET)
        if init_script:
            await page.add_init_script(init_script)
        await page.goto(server)
        await page.wait_for_function("() => window.__sockets && window.__sockets.length >= 1")
        try:
            yield page
        finally:
            await browser.close()


@pytest.fixture
def server(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return live_server


def test_busy_close_after_open_keeps_backing_off_until_hello(server):
    async def run():
        async with fake_phone(server) as page:
            attempt = lambda: page.evaluate("() => window.Udyam.state.reconnectAttempt")
            sockets = lambda: page.evaluate("() => window.__sockets.length")

            # First socket is turned away busy (4429) after accepting: backoff starts at 1 s.
            await page.evaluate("() => window.__sockets[0].__open()")
            await page.evaluate("() => window.__sockets[0].__close(4429)")
            assert await attempt() == 1
            started = time.monotonic()
            await page.wait_for_function("() => window.__sockets.length >= 2", timeout=5000)

            # Transport open on the retry must not reset the attempt: only a hello may.
            await page.evaluate("() => window.__sockets[1].__open()")
            assert await attempt() == 1
            await page.evaluate("() => window.__sockets[1].__close(4429)")
            assert await attempt() == 2
            await page.wait_for_function("() => window.__sockets.length >= 3", timeout=6000)
            # The second wait was the 2 s step, not 1 s again: busy retries keep backing off.
            assert time.monotonic() - started >= 2.7  # ~1 s first retry + ~2 s second, minus slack

            # This retry lands: the hello resets the backoff.
            await page.evaluate("() => window.__sockets[2].__open()")
            assert await attempt() == 2
            await page.evaluate("(msg) => window.__sockets[2].__message(msg)", HELLO)
            assert await attempt() == 0
            await page.evaluate("() => window.__sockets[2].__close(1006)")
            await page.wait_for_function("() => window.__sockets.length >= 4", timeout=5000)

            # A wrong access code (4401) stays terminal: no retry follows it.
            await page.evaluate("() => window.__sockets[3].__open()")
            await page.evaluate("() => window.__sockets[3].__close(4401)")
            await asyncio.sleep(1.4)  # past the 1 s a retry would have taken
            assert await sockets() == 4
            return page.errors

    assert asyncio.run(run()) == []


def test_congested_mic_frames_are_dropped_then_sending_resumes(server):
    async def run():
        async with fake_phone(server, SLOW_MIC) as page:
            live_audio = lambda: page.evaluate(
                "() => window.Udyam.state.ws.sent.filter((s) => s.includes('\"live_audio\"')).length"
            )

            await page.evaluate("() => window.__sockets[0].__open()")
            await page.evaluate("(msg) => window.__sockets[0].__message(msg)", HELLO)
            await page.evaluate("Object.assign(window.Udyam.state.config, { live: true, llm: true })")
            await page.evaluate("void window.Udyam.live.start()")
            await page.evaluate("window.__grant()")
            await page.wait_for_function("() => window.__worklets.length >= 1")
            await page.wait_for_function(
                "() => window.Udyam.state.ws.sent.some((s) => s.includes('\"live_start\"'))"
            )
            # Detach the granted mic so only frames fed by hand reach live.js (deterministic counts).
            await page.evaluate("() => (window.__mediaSources || []).forEach((s) => { try { s.disconnect(); } catch (_) {} })")
            await page.evaluate("window.Udyam.live.onState({ on: true })")

            def inject(count):
                return page.evaluate(
                    "(n) => { const w = window.__worklets[window.__worklets.length - 1];"
                    " for (let i = 0; i < n; i += 1) w.port.onmessage({ data: { pcm: new ArrayBuffer(3200), level: 0.2 } }); }",
                    count,
                )

            assert await live_audio() == 0
            # Congested socket: mic frames are skipped, not queued...
            await page.evaluate("() => { window.Udyam.state.ws.bufferedAmount = 1000000; }")
            await inject(3)
            assert await live_audio() == 0
            # ...but control messages still go out while congested, from both the socket send
            # helper and live.js itself (resume re-asks for listening with a live_start).
            await page.evaluate("window.Udyam.ws.send({ type: 'set_lang', lang: 'hi' })")
            await page.evaluate("window.Udyam.live.resume()")
            sent = await page.evaluate("() => window.Udyam.state.ws.sent")
            assert any(json.loads(s) == {"type": "set_lang", "lang": "hi"} for s in sent)
            assert [json.loads(s)["type"] for s in sent].count("live_start") == 2
            await page.evaluate("window.Udyam.live.onState({ on: true })")  # resume cleared running
            await inject(1)
            assert await live_audio() == 0

            # Privacy still wins after the drain: with the secure box open no mic frame goes out,
            # and the skipped frames above were dropped rather than held for later.
            await page.evaluate("() => { window.Udyam.state.ws.bufferedAmount = 0; }")
            await page.evaluate(
                "() => { const U = window.Udyam; U.state.currentSecureKind = 'aadhaar'; U.el.secureSheet.hidden = false; }"
            )
            await inject(2)
            assert await live_audio() == 0

            # Box closed and socket drained: sending resumes on its own, no restart needed.
            await page.evaluate(
                "() => { const U = window.Udyam; U.state.currentSecureKind = null; U.el.secureSheet.hidden = true; }"
            )
            await inject(2)
            assert await live_audio() == 2
            return page.errors

    assert asyncio.run(run()) == []
