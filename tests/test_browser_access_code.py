"""F052 in a real Chromium, with a fake access code: /#code=... is stripped on load, kept only in memory,
sent as a WebSocket subprotocol (not in the socket URL), and reused on reconnect. Runs only where
Playwright and a Chromium are installed (REQUIRE_BROWSER=1 in CI turns a skip into a failure)."""

import asyncio
import base64
import os

import pytest

FAKE_CODE = "fake-test-code-42"


@pytest.fixture
def gated_server(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("ACCESS_CODE", FAKE_CODE)  # A test value only; no real key is involved.
    return live_server


def test_fragment_access_code_is_stripped_from_url_and_reused_on_reconnect(gated_server):
    encoded = base64.urlsafe_b64encode(FAKE_CODE.encode()).decode().rstrip("=")

    async def run():
        playwright = pytest.importorskip("playwright.async_api")
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            page = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
            errors, ws_urls, request_urls = [], [], []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("websocket", lambda ws: ws_urls.append(ws.url))
            page.on("request", lambda req: request_urls.append(req.url))
            # Other URL components (a query param, another fragment param) must survive the strip.
            await page.goto(f"{gated_server}/?keep=1#code={FAKE_CODE}&section=chat")
            await page.wait_for_function(
                "() => window.Udyam && window.Udyam.state.ws && window.Udyam.state.ws.readyState === 1"
            )
            if await page.locator("#btn-lang-proceed").is_visible():
                await page.click("#btn-lang-proceed")
            page_url = page.url
            protocol = await page.evaluate("() => window.Udyam.state.ws.protocol")
            stored = await page.evaluate(
                "() => [localStorage, sessionStorage].map((s) => "
                "Array.from({length: s.length}, (_, i) => s.getItem(s.key(i))).join(' ')).join(' ')"
            )
            # Reconnect: closing the socket schedules a fresh one from the in-memory code alone.
            await page.evaluate("() => { window.__firstWs = window.Udyam.state.ws; window.__firstWs.close(); }")
            await page.wait_for_function(
                "() => window.Udyam.state.ws !== window.__firstWs && window.Udyam.state.ws.readyState === 1",
                timeout=15000,
            )
            await page.wait_for_timeout(300)
            await browser.close()
            return page_url, protocol, stored, ws_urls, request_urls, page.url, errors

    first_url, protocol, stored, ws_urls, request_urls, url_after, errors = asyncio.run(run())
    for url in (first_url, url_after):
        assert FAKE_CODE not in url and encoded not in url
        assert "keep=1" in url and "section=chat" in url  # Preserved by history.replaceState.
    assert protocol == "udyam1"  # The benign token is selected; the credential token never is.
    assert FAKE_CODE not in protocol and encoded not in protocol
    assert FAKE_CODE not in stored and encoded not in stored  # Memory only: no web storage.
    assert len(ws_urls) >= 2  # The initial socket and the reconnect.
    assert all(FAKE_CODE not in url and encoded not in url for url in ws_urls)
    # The document request itself is sent without a fragment; nothing after load carries the code either.
    assert all(FAKE_CODE not in url and encoded not in url for url in request_urls)
    assert errors == []
