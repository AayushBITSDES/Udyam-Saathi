"""Hosted links in local Chromium. No real code, model or speech provider is used."""

import asyncio
import base64
import json
import os
from urllib.parse import quote

import pytest

FAKE_CODE = "fake-test-code-42 +&₹/="


@pytest.mark.parametrize("legacy", [False, True], ids=["fragment", "legacy-query"])
def test_code_removed_before_reconnect_and_both_sockets_authenticated(live_server, monkeypatch, legacy):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("ACCESS_CODE", FAKE_CODE)
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    code = quote(FAKE_CODE, safe="")
    encoded = base64.urlsafe_b64encode(FAKE_CODE.encode()).decode().rstrip("=")
    link = f"?keep=1&code={code}#chat" if legacy else f"?keep=1#code={code}&section=chat"
    clean = f"{live_server}/?keep=1" + ("#chat" if legacy else "#section=chat")

    async def run():
        playwright = pytest.importorskip("playwright.async_api")
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            page = await browser.new_page()
            errors, requests, sockets = [], [], []
            hellos = asyncio.Queue()

            def observe(ws):
                sockets.append(ws)

                def received(payload):
                    if isinstance(payload, str) and json.loads(payload).get("type") == "hello":
                        hellos.put_nowait(ws)

                ws.on("framereceived", received)

            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("websocket", observe)
            page.on("request", lambda request: requests.append(request.url))
            try:
                await page.goto(f"{live_server}/{link}")
                for attempt in range(2):
                    # The socket opens even on a refusal. Only a new hello proves authentication.
                    accepted = await asyncio.wait_for(hellos.get(), timeout=15)
                    assert accepted is sockets[attempt]
                    assert await page.evaluate("window.Udyam.state.ws.protocol") == "udyam1"
                    assert await page.evaluate("typeof window.UdyamAccessCode") == "undefined"
                    assert page.url == clean
                    if not attempt:
                        await page.evaluate("window.Udyam.state.ws.close()")
                stored = await page.evaluate("JSON.stringify([localStorage, sessionStorage])")
                assert FAKE_CODE not in stored and encoded not in stored
                assert len(sockets) == 2
                # A legacy link already disclosed its query on the initial document request only.
                urls = requests[1 if legacy else 0:] + [ws.url for ws in sockets]
                assert all("fake-test-code" not in url and encoded not in url for url in urls)
                assert not errors
            finally:
                await browser.close()

    asyncio.run(run())
