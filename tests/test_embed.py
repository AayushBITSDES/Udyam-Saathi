"""The widget: a listed site shows the app in a frame it cannot reach into; any other site cannot show it."""

import asyncio
import os
import threading
import urllib.request
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import partners
from app.headers import embed_origins
from app.link import LINKS
from scripts import partner as partner_script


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
    """Another site, on its own origin, with the widget on its page. Its server swaps `secret` for tokens."""
    page = f"""<!DOCTYPE html><title>Host</title><script src="{live_server}/embed.js"></script>
      <div id="here" style="height: 720px"></div>""".encode()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (http.server's name)
            body = page
            if self.path == "/token":
                ask = urllib.request.Request(f"{live_server}/api/partner/token", method="POST",
                                             headers={"Authorization": f"Bearer {server.secret}"})
                with urllib.request.urlopen(ask) as answer:
                    body = answer.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.url = f"http://127.0.0.1:{server.server_port}"
    yield server
    server.shutdown()
    server.server_close()


@asynccontextmanager
async def host_page(url):
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        try:
            browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except Exception as exc:
            pytest.skip(f"No Chromium: {type(exc).__name__}")
        try:
            page = await browser.new_page()
            await page.goto(url)
            yield page
        finally:
            await browser.close()


@pytest.mark.parametrize("listed", [True, False])
def test_the_widget_on_another_site(live_server, host_site, monkeypatch, listed):
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    monkeypatch.setenv("EMBED_ORIGINS", host_site.url if listed else "https://someone-else.example")

    async def run():
        async with host_page(host_site.url) as page:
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

    asyncio.run(run())


MOUNT_PARTNER = """() => {
  window.asked = 0;
  window.widget = UdyamSaathi.mount('#here', {
    partner: 'acme',
    getToken: async () => { window.asked += 1; return (await (await fetch('/token')).json()).token; },
  });
}"""


def test_a_partners_widget_gets_its_own_tokens(live_server, host_site, monkeypatch, tmp_path, capsys):
    path = tmp_path / "partners.json"
    assert partner_script.main([str(path), "acme", host_site.url]) == 0
    host_site.secret = capsys.readouterr().out.split()[-1]
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    monkeypatch.setenv("PARTNERS_FILE", str(path))

    async def run():
        async with host_page(host_site.url) as page:
            await page.evaluate(MOUNT_PARTNER)
            app = page.frame_locator("#here iframe")
            await app.locator(".conn-open").wait_for(state="attached")
            assert await app.frame_locator("#portal-frame").locator("#f-name").count() == 1
            frame = next(f for f in page.frames if f.url.startswith(f"{live_server}/?partner=acme"))
            await frame.wait_for_function("() => Udyam.state.wsJoined")

            # A dropped connection comes back to the same conversation, with no new token.
            await frame.evaluate("() => { window.first = Udyam.state.resumeToken; Udyam.state.ws.close(4000); }")
            await frame.wait_for_function("() => !Udyam.state.wsJoined")
            await frame.wait_for_function("() => Udyam.state.wsJoined && Udyam.state.resumeToken === window.first")
            asked_after_drop = await page.evaluate("window.asked")

            # Once that conversation is over, the widget asks for a token and starts another.
            LINKS[await frame.evaluate("window.first")].given_up.set()
            await frame.evaluate("() => Udyam.state.ws.close(4000)")
            await frame.wait_for_function(
                "() => Udyam.state.wsJoined && Udyam.state.resumeToken !== window.first", timeout=20000)
            asked_at_last = await page.evaluate("window.asked")

            # And with no token to be had it stops asking, and says so.
            await page.evaluate("() => { widget.unmount(); }")
            await page.evaluate("""() => { window.asked = 0; window.widget = UdyamSaathi.mount('#here', {
              partner: 'acme', getToken: () => { window.asked += 1; throw new Error('signed out'); } }); }""")
            await app.get_by_text("Something went wrong. Please try again.").first.wait_for(
                state="attached", timeout=20000)
            return asked_after_drop, asked_at_last, await page.evaluate("window.asked")

    assert asyncio.run(run()) == (1, 2, 3)
    assert partners.STARTED.total() >= 2
