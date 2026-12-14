"""F044: the phone UI through the real app WebSocket and the server-side browser driver to the local
official stand-in (tests/fixtures/official.html), for the Aadhaar OTP journey and back.

Existing coverage injects events into the phone and exercises the official driver directly; this test
bridges the two. The owner types in the chat, enters Aadhaar in the secure sheet, taps Correct on the
read-back card, then taps the declaration and Validate & Generate OTP on the portal screencast and
types the OTP in the sheet the form's otp_sent opens. The synthetic OTP must land only in the form's
OTP box, and the verification must come back to the phone's chat.

Local only, by construction: the app and the fixture both bind 127.0.0.1, PORTAL_OFFICIAL_URL is forced
to the fixture's own origin, proxies are dropped, and provider keys are unset (the model and speech are
the fakes from conftest). The fixture's receipt page is not served and Submit is never pressed.
Skipped unless Playwright and a Chromium are installed; REQUIRE_BROWSER=1 turns that skip into a failure.
"""

import asyncio
import json
import os
import threading
from contextlib import asynccontextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from starlette.datastructures import State

from app import main
from app.main import app
from tests.conftest import calls, function_call, make_agent, say

FIXTURES = Path(__file__).parent / "fixtures"
PREFIX = "ctl00_ContentPlaceHolder1_"
AADHAAR, NAME, OTP = "234567890124", "Sunita Devi", "123456"  # The fixture's OTP is 123456, and only it.
VERIFIED_TEXT = "Your Aadhaar OTP is verified on the form."

SERVER_STATE_JS = """() => {
  const P = __PREFIX__;
  const el = (id) => document.getElementById(P + id);
  const rect = (id) => { const r = el(id) && el(id).getBoundingClientRect();
    return r ? { top: r.top, bottom: r.bottom } : null; };
  const inView = (id) => { const r = rect(id); return !!r && r.bottom > 0 && r.top < window.innerHeight; };
  return {
    url: location.href, origin: location.origin,
    aadhaar: el("txtadharno")?.value ?? null, name: el("txtownername")?.value ?? null,
    checked: !!el("chkDecarationA")?.checked,
    otpHidden: el("otpBlock")?.hidden ?? null, otpValue: el("txtOtp1")?.value ?? null,
    panHidden: el("panBlock")?.hidden ?? null, restHidden: el("restBlock")?.hidden ?? null,
    declInView: inView("chkDecarationA"), btnInView: inView("btnValidateAadhaar"),
  };
}""".replace("__PREFIX__", json.dumps(PREFIX))


class FixtureHandler(BaseHTTPRequestHandler):
    """The stand-in form only, on loopback. receipt.html is deliberately not served: this journey
    never submits, and the fixture must not be able to complete a registration."""

    def log_message(self, *args):
        return None

    def do_GET(self):  # noqa: N802 (http.server's name)
        name = self.path.lstrip("/").split("?")[0]
        if name not in ("official.html", "track.js"):
            self.send_error(404)
            return
        body = (FIXTURES / name).read_bytes().replace(b"__PORT__", str(self.server.server_port).encode())
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if name.endswith(".html") else "text/javascript")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def official_fixture():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/official.html"
    assert urlsplit(url).hostname == "127.0.0.1" and urlsplit(url).scheme == "http"
    yield url
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


@asynccontextmanager
async def phone(server):
    """The real phone page in Chromium, capturing both directions of its WebSocket (no injected events)."""
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        try:
            browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except Exception as exc:
            pytest.skip(f"No Chromium: {type(exc).__name__}")
        page = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
        page.sent, page.received, page.errors = [], [], []
        page.on("pageerror", lambda exc: page.errors.append(str(exc)))

        def on_socket(ws):
            ws.on("framesent", lambda payload: page.sent.append(payload))
            ws.on("framereceived", lambda payload: page.received.append(payload))

        page.on("websocket", on_socket)
        await page.goto(server)
        await page.wait_for_function(
            "() => window.Udyam && window.Udyam.state.ws && window.Udyam.state.ws.readyState === 1")
        if await page.locator("#btn-lang-proceed").is_visible():
            await page.click("#btn-lang-proceed")
        try:
            yield page
        finally:
            with suppress(Exception):
                await browser.close()


def _json_frames(raw):
    out = []
    for frame in raw:
        if not isinstance(frame, str):
            continue
        try:
            out.append(json.loads(frame))
        except ValueError:
            continue
    return out


def test_phone_otp_sheet_verifies_aadhaar_on_the_local_official_fixture(
        live_server, monkeypatch, official_fixture):
    # Force every URL local and every provider off before the phone connects. PORTAL_OFFICIAL_URL is the
    # only form origin the server-side driver may open or type into.
    for name in ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL", "LLM_MODEL", "LLM_PROVIDER",
                 "ACCESS_CODE", "PORTAL_PROXY", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_WINDOW", "0")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setenv("PORTAL_OFFICIAL_URL", official_fixture)
    monkeypatch.setenv("PORTAL_BASE_URL", live_server)
    assert urlsplit(live_server).hostname == "127.0.0.1"
    assert urlsplit(official_fixture).hostname == "127.0.0.1"
    # Other tests run the app lifespan on TestClient loops. Give this server its own Chromium and
    # close it on the same loop, even if a later assertion fails.
    host = main.BrowserHost()

    agent, responses = make_agent(
        calls(function_call("ask_secure", kind="aadhaar", prompt="Please enter your Aadhaar number")),
        say("Please enter your Aadhaar number in the secure box."),
        calls(function_call("fill_portal", names=["aadhaar"])),
        say("What is your name as per Aadhaar?"),
        calls(function_call("save_field", name="name", value=NAME),
              function_call("read_back", names=["name"])),
        say("Please check your name."),
        calls(function_call("portal_action", action="generate_otp")),
        say("Tick the declaration on the form, then press Validate and Generate OTP."),
        say(VERIFIED_TEXT),
    )
    # State proxies attributes to a mapping. Patching individual attributes can delete them on
    # teardown instead of restoring them, breaking the next socket on the session-scoped server.
    monkeypatch.setattr(app, "state", State({
        "assistant": agent, "browser": host, "sarvam": None, "connections": 0,
    }))

    # Capture the server-side driver (and its event loop) so the test can read the fixture page. The
    # driver is only ever read; every interaction below goes through the phone.
    real_open, captured = main.open_driver, {}

    async def capture_open(*args, **kwargs):
        captured["loop"] = asyncio.get_running_loop()
        driver = await real_open(*args, **kwargs)
        if driver is not None:
            captured["driver"] = driver
        return driver

    monkeypatch.setattr(main, "open_driver", capture_open)

    async def run():
        async with phone(live_server) as page:
            page.set_default_timeout(20000)
            # The phone stays locked until it has acknowledged the official destination itself.
            await page.wait_for_function("() => !document.getElementById('pane-chat').inert", timeout=45000)
            await page.wait_for_function("() => window.Udyam.state.portalMode === 'browser'", timeout=45000)
            driver, loop = captured["driver"], captured["loop"]
            assert driver.page.url.startswith(official_fixture.rsplit("/", 1)[0] + "/")

            def on_server(coro):
                return asyncio.wait_for(asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, loop)), 15)

            async def server_state():
                async def read():
                    return await driver.page.evaluate(SERVER_STATE_JS)
                return await on_server(read())

            async def wait_state(check, what, timeout=25):
                deadline = asyncio.get_running_loop().time() + timeout
                state = None
                while asyncio.get_running_loop().time() < deadline:
                    state = await server_state()
                    if check(state):
                        return state
                    await asyncio.sleep(0.15)
                raise AssertionError(f"timed out waiting for {what}; form state is {state}")

            async def tap_portal(selector):
                """An owner tap on the screencast picture: the phone's own pointer handlers turn it into
                portal_input, so it reaches the form only as the owner's click."""
                async def box():
                    return await driver.page.locator(selector).bounding_box()
                found = await on_server(box())
                assert found, f"{selector} has no box on the form"
                centre = (found["x"] + found["width"] / 2, found["y"] + found["height"] / 2)
                await page.wait_for_function(
                    "(w) => { const el = document.querySelector('.portal-view img');"
                    " return el && el.complete && el.naturalWidth === w && el.naturalHeight > 0; }",
                    arg=driver.size[0], timeout=20000)
                img_box = await page.locator(".portal-view img").bounding_box()
                natural = await page.evaluate(
                    "() => { const el = document.querySelector('.portal-view img');"
                    " return { w: el.naturalWidth, h: el.naturalHeight }; }")
                await page.mouse.click(
                    img_box["x"] + centre[0] * img_box["width"] / natural["w"],
                    img_box["y"] + centre[1] * img_box["height"] / natural["h"],
                )

            text_mode = False

            async def send_chat(text):
                nonlocal text_mode
                if not text_mode:
                    await page.click("#btn-type")
                    text_mode = True
                await page.fill("#text-input", text)
                await page.click("#btn-send")

            config = await page.evaluate("window.Udyam.state.config")
            await send_chat("I want to register my business")
            await page.wait_for_selector(
                '.secure-offer-row[data-secure-kind="aadhaar"] .choice-open', state="visible")
            await page.click('.secure-offer-row[data-secure-kind="aadhaar"] .choice-open')
            await page.wait_for_selector("#secure-sheet", state="visible")
            spaced = " ".join(AADHAAR[i:i + 4] for i in range(0, 12, 4))
            await page.fill("#secure-input", spaced)
            await page.fill("#secure-input-confirm", spaced)  # Aadhaar is typed twice.
            await page.click("#btn-secure-submit")
            await page.wait_for_function(
                "() => document.getElementById('transcript').textContent.includes('What is your name')")
            await send_chat(NAME)
            await page.wait_for_selector(".readback-card .readback-yes-btn", state="visible")
            await page.click(".readback-card .readback-yes-btn")
            await page.wait_for_function(
                "() => document.getElementById('transcript').textContent.includes('Tick the declaration')")
            await page.wait_for_function(
                "() => document.getElementById('pane-portal').classList.contains('active')")

            # The model's generate_otp only brought the button into view: nothing ticked, nothing pressed,
            # and no otp_sent has been relayed yet. Ticking and pressing are the owner's taps below.
            await wait_state(
                lambda s: s["aadhaar"] == AADHAAR and s["name"] == NAME and s["btnInView"],
                "Aadhaar and name filled on the fixture form")
            await on_server(driver.jobs.join())  # Include the completed generate_otp action in this check.
            before_taps = await server_state()
            received_before_taps = list(page.received)

            await tap_portal(f"#{PREFIX}chkDecarationA")
            after_tick = await wait_state(lambda s: s["checked"], "declaration ticked by the owner tap")
            await tap_portal(f"#{PREFIX}btnValidateAadhaar")
            await wait_state(lambda s: not s["otpHidden"], "OTP box shown by the owner's Validate tap")
            await page.wait_for_selector("#secure-sheet", state="visible")
            await page.wait_for_function("() => window.Udyam.state.currentSecureKind === 'otp'")
            await page.fill("#secure-input", OTP)
            await page.click("#btn-secure-submit")

            await page.wait_for_function(
                "() => document.getElementById('pane-chat').classList.contains('active')"
                " && document.getElementById('transcript').textContent.includes(%s)" % json.dumps(VERIFIED_TEXT),
                timeout=30000)
            await page.wait_for_function("() => document.getElementById('typing-indicator').hidden", timeout=30000)
            final = await wait_state(
                lambda s: s["otpValue"] == OTP and not s["panHidden"], "synthetic OTP verified on the form")
            return {
                "config": config, "before_taps": before_taps, "after_tick": after_tick, "final": final,
                "received_before_taps": received_before_taps, "sent": list(page.sent),
                "received": list(page.received), "errors": list(page.errors),
                "chat": await page.evaluate("document.getElementById('transcript').innerText"),
                "ai_view": await page.evaluate("document.getElementById('ai-view-text').textContent"),
                "origin": official_fixture.rsplit("/", 1)[0],
            }

    try:
        result = asyncio.run(run())
    finally:
        if "loop" in captured:
            asyncio.run_coroutine_threadsafe(host.close(), captured["loop"]).result(timeout=15)
    before, after_tick, final = result["before_taps"], result["after_tick"], result["final"]

    # Owner-only: after the model's generate_otp the declaration was unticked and the OTP box hidden, and
    # ticking the declaration alone still did not send an OTP (that took the owner's Validate tap).
    assert before["checked"] is False and before["otpHidden"] is True and before["panHidden"] is True
    relayed_before = [m.get("data", {}).get("type") for m in _json_frames(result["received_before_taps"])
                      if m.get("type") == "portal_relay"]
    assert "otp_sent" not in relayed_before and "otp_verified" not in relayed_before
    assert after_tick["checked"] is True and after_tick["otpHidden"] is True

    # The right fields hold the right values, on the fixture's own origin only, and nothing submitted:
    # the receipt page was never served and the rest of the form never opened.
    assert final["aadhaar"] == AADHAAR and final["name"] == NAME
    assert final["otpValue"] == OTP and final["panHidden"] is False and final["restHidden"] is True
    fixture_origin = f"http://127.0.0.1:{urlsplit(official_fixture).port}"
    assert final["origin"] == result["origin"] == fixture_origin
    assert final["url"].startswith(result["origin"] + "/official.html") and "receipt" not in final["url"]

    # No keys were configured: the phone saw a keyless config, and the scripted fake model was the only one.
    assert result["config"]["llm"] is False and result["config"]["sarvam"] is False
    assert len(responses.calls) == 9

    # The OTP went only to the form: exactly one phone-sent frame carries it, the owner's portal_input to
    # the server-side driver. Nothing it triggered came back with it, and neither the model nor the chat
    # (or the "what the AI sees" panel) ever held it.
    sent = _json_frames(result["sent"])
    assert [m for m in sent if OTP in json.dumps(m)] == [
        {"type": "portal_input", "kind": "otp", "box": "aadhaar", "value": OTP}]
    assert not any(OTP in frame for frame in result["received"] if isinstance(frame, str))
    assert OTP not in json.dumps(responses.calls, default=str)
    assert OTP not in result["chat"] and OTP not in result["ai_view"]
    relayed = [m["data"]["type"] for m in _json_frames(result["received"]) if m.get("type") == "portal_relay"]
    assert relayed == ["otp_sent", "otp_verified"]

    # Successful verification reached the UI, and the phone page stayed error-free throughout.
    assert VERIFIED_TEXT in result["chat"]
    assert result["errors"] == []
