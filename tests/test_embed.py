"""The widget: a listed site shows the app in a frame it cannot reach into; any other site cannot show it."""

import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.headers import embed_origins


@pytest.mark.parametrize("setting, sites", [
    ("", []),
    ("https://App.example.com/, http://localhost:8080", ["https://app.example.com", "http://localhost:8080"]),
    ("*, https://*, app.example.com, https://a.example/path, https://a.example; script-src *", []),
])
def test_only_whole_origins_count(monkeypatch, setting, sites):
    monkeypatch.setenv("EMBED_ORIGINS", setting)
    assert embed_origins() == sites


def test_listed_sites_may_frame_every_page(ws_client, monkeypatch):
    monkeypatch.setenv("EMBED_ORIGINS", "https://app.example.com")
    with ws_client() as client:
        for path in ("/", "/portal/"):  # The form is a frame in the app's frame, so it must allow the site too.
            headers = client.get(path).headers
            assert "frame-ancestors 'self' https://app.example.com;" in headers["content-security-policy"]
            assert "x-frame-options" not in headers


@pytest.fixture
def host_site(live_server):
    """Another site, on its own origin, with the widget on its page."""
    page = f"""<!DOCTYPE html><title>Host</title><script src="{live_server}/embed.js"></script>
      <div id="here" style="height: 720px"></div>""".encode()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (http.server's name)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("listed", [True, False])
def test_the_widget_on_another_site(live_server, host_site, monkeypatch, listed):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    monkeypatch.setenv("EMBED_ORIGINS", host_site if listed else "https://someone-else.example")

    async def run():
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            try:
                page = await browser.new_page()
                await page.goto(host_site)
                await page.evaluate("() => { window.widget = UdyamSaathi.mount('#here'); }")
                app = page.frame_locator("#here iframe")
                if not listed:
                    await page.wait_for_timeout(1500)
                    assert await app.locator("#btn-menu").count() == 0
                    return
                await app.locator(".conn-open").wait_for(state="attached")  # Its own origin: the socket opens.
                assert await app.frame_locator("#portal-frame").locator("#f-name").count() == 1
                frame = next(f for f in page.frames if f.url.rstrip("/") == live_server)
                allowed = "name => document.featurePolicy.allowsFeature(name)"
                assert await frame.evaluate(allowed, "microphone") and await frame.evaluate(allowed, "camera")
                reach = await page.evaluate("""() => {
                    const tried = [widget.frame.contentDocument];
                    for (const read of [w => w.Udyam, w => w.document, w => w.frames[0].document]) {
                        try { tried.push(read(widget.frame.contentWindow)); } catch (error) { tried.push(error.name); }
                    }
                    return tried;
                }""")
                assert reach == [None, "SecurityError", "SecurityError", "SecurityError"]
                await page.evaluate("() => widget.unmount()")
                assert await page.locator("#here iframe").count() == 0
            finally:
                await browser.close()

    asyncio.run(run())
