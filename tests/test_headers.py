"""Security headers: other sites cannot frame the app, and its own pages still work under the policy."""

import asyncio
import os

import pytest

from app.headers import content_policy, inline_script_hashes
from app.main import WEB


@pytest.mark.parametrize("path", ["/", "/portal/", "/app.js", "/api/config", "/nothing-here"])
def test_every_answer_carries_the_headers(ws_client, path):
    with ws_client() as client:
        headers = client.get(path).headers
    assert "frame-ancestors 'self'" in headers["content-security-policy"]
    assert headers["x-frame-options"] == "SAMEORIGIN"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert "microphone=(self)" in headers["permissions-policy"]
    assert "strict-transport-security" not in headers  # Plain HTTP: a local run must not be pinned to HTTPS.


def test_https_answers_ask_for_https_next_time(ws_client):
    with ws_client() as client:
        assert "max-age=" in client.get("https://testserver/").headers["strict-transport-security"]


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_pages_are_off(ws_client, path):
    with ws_client() as client:
        assert client.get(path).status_code == 404


def test_the_policy_allows_no_inline_script_but_the_pages_own():
    hashes = inline_script_hashes(WEB)
    assert len(hashes) == 1  # index.html takes the access code out of the address. A new one is a choice.
    policy = content_policy(hashes, "saathi.example")
    assert "unsafe" not in policy and hashes[0] in policy
    assert "connect-src 'self' ws://saathi.example wss://saathi.example" in policy


@pytest.mark.parametrize("host", ["", "x; script-src *", "a b", "evil.example/path"])
def test_a_strange_host_header_adds_nothing_to_the_policy(host):
    assert "connect-src 'self';" in content_policy([], host)


def test_the_app_works_under_the_policy_and_another_site_cannot_frame_it(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("PORTAL_MODE", "iframe")

    async def run():
        playwright = pytest.importorskip("playwright.async_api")
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            try:
                page = await browser.new_page()
                blocked = []
                await page.expose_function("blockedByPolicy", lambda what: blocked.append(what))
                await page.add_init_script(
                    "document.addEventListener('securitypolicyviolation',"
                    " (e) => window.top.blockedByPolicy && window.top.blockedByPolicy(e.violatedDirective + ' ' + e.blockedURI))"
                )
                await page.goto(live_server)
                await page.wait_for_selector(".conn-open", state="attached")
                form = page.frame_locator("#portal-frame")
                assert await form.locator("#f-name").count() == 1  # The practice form loads in its frame.
                heights = await page.evaluate("""async () => {
                    Udyam.chat.ensureListening();  // The meter, whose bars had inline styles.
                    const ctx = new AudioContext();
                    await ctx.audioWorklet.addModule("pcm-worklet.js");
                    const img = new Image();
                    img.src = URL.createObjectURL(new Blob([new Uint8Array(4)], { type: "image/jpeg" }));
                    await new Promise((done) => { img.onerror = img.onload = done; });
                    return [...document.querySelectorAll("#listen-live .meter i")].map((bar) => bar.style.height);
                }""")
                assert heights == ["6px"] * 34
                assert blocked == []

                injected = await page.evaluate("""() => {
                    const script = document.createElement("script");
                    script.textContent = "window.injected = true";
                    document.body.append(script);
                    return window.injected === true;
                }""")
                assert not injected

                other = await browser.new_page()  # A page of no origin the app knows, framing it.
                await other.set_content(f'<iframe src="{live_server}/"></iframe>')
                await other.wait_for_timeout(1000)
                framed = other.frames[1]
                assert not framed.url.startswith(live_server) or await framed.locator("#btn-menu").count() == 0
            finally:
                await browser.close()

    asyncio.run(run())
