"""Phase F against a real Chromium: keystroke fills, the owner's forwarded taps, and Submit guarded.

Skipped unless Python Playwright and a Chromium are installed (not in CI). Locally:
    pip install -r requirements-browser.txt && playwright install chromium   (or set PORTAL_CHROMIUM)
"""

import asyncio
import os
import socket
import threading
import time

import pytest

playwright = pytest.importorskip("playwright.async_api")

from app.browser_portal import PortalDriver  # noqa: E402

FIELDS = [
    ("organisation_type", "Proprietary"), ("pan", "ABCDE1234F"), ("pan_name", "SUNITA DEVI"), ("pan_dob", "12/08/1986"),
]
REST = [
    ("itr_filed", "No"), ("gstin", "Exempted"), ("investment", "50000"), ("turnover", "300000"),
    ("business_name", "Sunita Catering"), ("mobile", "9876543210"), ("email", "s@example.com"),
    ("social_category", "OBC"), ("gender", "Female"), ("divyang", "No"), ("address_flat", "12"),
    ("address_village", "Kalyan"), ("address_city", "Kalyan"), ("pin", "421301"), ("state", "Maharashtra"),
    ("district", "Thane"), ("incorporation_date", "15/03/2024"), ("start_date", "15/03/2024"),
    ("bank_name", "State Bank of India"), ("ifsc", "SBIN0001624"), ("bank_account", "123456789012"),
    ("activity", "Services"), ("nic_code", "56210 Event catering"), ("workers_male", "0"), ("workers_female", "2"),
]


@pytest.fixture(scope="module")
def server():
    import uvicorn

    from app.main import app

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(5)


async def centre(page, selector):
    box = await page.locator(selector).bounding_box()
    return {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}


async def tap(driver, page, selector):
    await page.locator(selector).scroll_into_view_if_needed()
    await driver.owner_input({"kind": "click", **await centre(page, selector)})


def test_real_chromium_fills_by_keystroke_and_only_the_owner_submits(server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent, frames = [], []

        async def send(event):
            sent.append(event)

        async def send_bytes(frame):
            frames.append(frame)

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, server, send, send_bytes=send_bytes)
            await driver.start_screencast()
            page = driver.page
            # The page can reach its own server only.
            assert await page.evaluate("fetch('https://example.com').then(() => 'out', () => 'blocked')") == "blocked"
            assert await page.evaluate("fetch('/api/portal/data').then(r => r.ok)")
            await driver.fill("aadhaar", "234567890124")
            await driver.fill("name", "Sunita Devi")
            assert await page.input_value("#f-aadhaar") == "XXXX XXXX 0124"  # Typed, then masked on blur.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await tap(driver, page, "#otp")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await tap(driver, page, "#btn-validate-otp")
            await page.wait_for_selector("#sec-pan:not([hidden])")
            for name, value in FIELDS:
                await driver.fill(name, value)
            await driver.action("validate_pan", demo=False)
            await page.wait_for_selector("#sec-rest:not([hidden])", timeout=10000)
            for name, value in REST:
                await driver.fill(name, value)
            await driver.action("add_plant", demo=False)
            await page.wait_for_function("() => !document.getElementById('btn-submit').disabled", timeout=60000)
            assert await page.evaluate("document.querySelector('input[name=gstin]:checked').value") == "Exempted"
            assert await page.input_value("#f-district") == "Thane"
            for selector in ("#btn-submit", "#confirm-ok", "#btn-final-submit"):
                with pytest.raises(PermissionError):
                    await driver.click(selector)
            assert await page.is_hidden("#confirm")
            await tap(driver, page, "#btn-submit")
            await page.wait_for_selector("#confirm:not([hidden])")
            for _ in range(2):
                await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
                await asyncio.sleep(0.2)
            await page.wait_for_selector("#final-otp-box:not([hidden])")
            await tap(driver, page, "#final-otp")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await tap(driver, page, "#btn-final-submit")
            await page.wait_for_selector("#certificate:not([hidden])", timeout=10000)
            for _ in range(20):  # The phone acks each frame it draws.
                await driver.owner_input({"kind": "ack"})
                await asyncio.sleep(0.05)
            await driver.close()
            await browser.close()
        return sent, frames

    sent, frames = asyncio.run(run())
    relayed = [event["data"]["type"] for event in sent if event["type"] == "portal_relay"]
    assert relayed == ["otp_sent", "otp_verified", "pan_validated", "otp_sent", "submitted"]
    assert len(frames) >= 2 and all(frame[12:14] == b"\xff\xd8" for frame in frames)  # JPEGs behind the header.
