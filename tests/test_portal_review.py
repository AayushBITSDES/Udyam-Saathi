"""Practice-portal screenshot review: masked before capture, section by section, ephemeral.

The fake page records the Playwright masks applied to each capture. Live controls must never change."""

import asyncio
import base64
import json
import os
from pathlib import Path

import pytest

from app.browser_portal import PortalDriver
from app.portal_review import SECTIONS, SENSITIVE

SECRETS = {
    "#f-aadhaar": "234567890124",
    "#f-pan": "ABCDE1234F",
    "#f-bank_account": "3047845896",
    "#otp": "654321",
    "#final-otp": "111222",
}
PRACTICE_URL = "http://127.0.0.1:3000/portal/index.html"
JPEG = b"\xff\xd8\xff\xe0" + b"fake-jpeg"


class FakeLocator:
    def __init__(self, page, selector):
        self.page, self.selector = page, selector

    async def count(self):
        return int(self.selector in self.page.values)

    async def screenshot(self, **kwargs):
        if self.page.fail_capture:
            raise TimeoutError()
        self.page.shots.append((self.selector, dict(self.page.values), kwargs))
        if self.page.on_shot:
            self.page.on_shot(self.selector)
        return JPEG


class FakeReviewPage:
    def __init__(self, url=PRACTICE_URL, visible=None, fail_capture=False):
        self.url = url
        self.values = dict(SECRETS)
        self.fail_capture = fail_capture
        self.visible = {selector for _, _, selector in SECTIONS} if visible is None else set(visible)
        self.shots, self.log, self.on_shot = [], [], None
        self.handlers, self.closed = {}, False

    def on(self, event, handler):
        self.handlers.setdefault(event, []).append(handler)

    def remove_listener(self, event, handler):
        if event in self.handlers:
            self.handlers[event] = [h for h in self.handlers[event] if h is not handler]

    def is_closed(self):
        return self.closed

    async def is_visible(self, selector):
        return selector in self.visible

    async def wait_for_function(self, script, **kwargs):
        return None

    def locator(self, selector):
        return FakeLocator(self, selector)

    async def evaluate(self, script, arg=None):
        if "postMessage" in script:
            self.log.append(("post", arg))
        return None

    def __getattr__(self, name):
        async def record(*args, **kwargs):
            self.log.append((name, *args))
        return record


class FakeCdp:
    def __init__(self):
        self.sent, self.handlers = [], {}

    def on(self, event, handler):
        self.handlers[event] = handler

    async def send(self, method, params=None):
        self.sent.append((method, params))


def driver_for(page, sent=None):
    async def send(event):
        if sent is not None:
            sent.append(event)

    async def send_bytes(frame):
        return None
    return PortalDriver(page, FakeCdp(), send, send_bytes=send_bytes)


def run(coro):
    return asyncio.run(coro)


def test_review_sends_masked_section_images_and_restores_the_form():
    async def go():
        sent, page = [], FakeReviewPage()
        driver = driver_for(page, sent)
        await driver.action("review_form", demo=False)
        await driver.close()
        return sent, page

    sent, page = run(go())
    reviews = [e for e in sent if e["type"] == "review_images"]
    assert len(reviews) == 1 and reviews[0]["ok"] is True and reviews[0]["reason"] == ""
    assert [s["id"] for s in reviews[0]["sections"]] == [s[0] for s in SECTIONS]
    for section in reviews[0]["sections"]:
        assert section["mime"] == "image/jpeg"
        assert base64.b64decode(section["image"]).startswith(b"\xff\xd8\xff")
    # Every shot was taken with the secrets masked, and the form holds its values again.
    assert page.shots
    for _, values, options in page.shots:
        assert values == SECRETS
        assert set(SENSITIVE) == set(SECRETS)
        assert set(SECRETS) <= {locator.selector for locator in options['mask']}
    assert page.values == SECRETS
    # Nothing secret, and no click or portal post, reached the wire or the page.
    wire = json.dumps(reviews)
    assert all(secret not in wire for secret in SECRETS.values())
    assert page.log == []


def test_review_skips_sections_the_portal_has_not_shown_yet():
    async def go():
        sent = []
        page = FakeReviewPage(visible={"#sec-aadhaar", "#sec-pan"})
        driver = driver_for(page, sent)
        await driver.apply({"type": "portal_action", "action": "review_form"})
        await driver.close()
        return sent

    review = [e for e in run(go()) if e["type"] == "review_images"][0]
    assert review["ok"] is True
    assert [s["id"] for s in review["sections"]] == ["aadhaar", "pan"]


def test_review_fails_closed_when_masking_cannot_be_verified():
    async def go():
        sent = []
        page = FakeReviewPage()
        del page.values['#otp']
        driver = driver_for(page, sent)
        await driver.action("review_form", demo=False)
        await driver.close()
        return sent, page

    sent, page = run(go())
    review = [e for e in sent if e["type"] == "review_images"][0]
    assert review == {"type": "review_images", "generation": review["generation"], "request": None,
                      "ok": False, "reason": "masked", "sections": []}
    assert page.shots == []  # A missing control means the template cannot be trusted.


def test_review_fails_closed_when_a_capture_times_out():
    async def go():
        sent = []
        page = FakeReviewPage(fail_capture=True)
        driver = driver_for(page, sent)
        await driver.action("review_form", demo=False)
        await driver.close()
        return sent

    review = [e for e in run(go()) if e["type"] == "review_images"][0]
    assert review["ok"] is False and review["sections"] == []


def test_a_change_during_capture_invalidates_the_review():
    async def go():
        sent = []
        page = FakeReviewPage()
        driver = driver_for(page, sent)
        page.on_shot = lambda _sel: setattr(driver, "_review_generation", driver._review_generation + 1)
        await driver.action("review_form", demo=False)
        generation = driver._review_generation
        await driver.close()
        return sent, page, generation

    sent, page, generation = run(go())
    review = [e for e in sent if e["type"] == "review_images"][0]
    assert review["ok"] is False and review["reason"] == "changed" and review["sections"] == []
    assert review["generation"] != generation  # Captured for an older form state.
    assert page.values == SECRETS


def test_owner_input_and_fills_invalidate_later_reviews_generation():
    async def go():
        sent, page = [], FakeReviewPage()
        driver = driver_for(page, sent)
        await driver.action("review_form", demo=False)
        first = sent[-1]["generation"]
        await driver.owner_input({"kind": "click", "x": 10, "y": 10})
        driver.enqueue({"type": "portal_fill", "name": "business_name", "value": "Sunita Catering"})
        await asyncio.wait_for(driver.jobs.join(), timeout=2)
        second_generation = driver._review_generation
        await driver.close()
        return first, second_generation

    first, later = run(go())
    assert later > first


def test_practice_section_capture_refuses_the_official_page():
    async def go():
        sent = []
        page = FakeReviewPage(url="https://udyamregistration.gov.in/UdyamRegistration.aspx")
        driver = driver_for(page, sent)
        await driver.action("review_form", demo=False)
        await driver.close()
        return sent, page

    sent, page = run(go())
    review = [e for e in sent if e["type"] == "review_images"][0]
    assert review["ok"] is False and review["reason"] == "manual" and review["sections"] == []
    assert page.shots == []


def test_review_wire_shape_is_only_sections_the_phone_can_hold_ephemerally():
    async def go():
        sent = []
        page = FakeReviewPage()
        driver = driver_for(page, sent)
        await driver.action("review_form", demo=False)
        await driver.close()
        return sent

    review = [e for e in run(go()) if e["type"] == "review_images"][0]
    # No field names beyond section titles, no values: the model and storage never see this event.
    assert set(review) == {"type", "generation", "request", "ok", "reason", "sections"}
    assert all(set(s) == {"id", "title", "mime", "image"} for s in review["sections"])


def test_review_on_the_real_practice_page_masks_and_restores(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        playwright = pytest.importorskip("playwright.async_api")
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")

            async def send(event):
                sent.append(event)

            sent = []
            driver = await PortalDriver.open(browser, live_server, send, width=412, height=860)
            try:
                await driver.page.fill("#f-aadhaar", SECRETS["#f-aadhaar"])
                await driver.page.fill("#f-name", "Sunita Devi")
                # The page displays Aadhaar masked once blurred (raw kept in dataset.raw): the
                # review must restore exactly that display, and must not touch the raw value.
                before_display = await driver.page.input_value("#f-aadhaar")
                before_raw = await driver.page.evaluate("() => document.querySelector('#f-aadhaar').dataset.raw")
                await driver.action("review_form", demo=False)
                restored = await driver.page.input_value("#f-aadhaar")
                raw_after = await driver.page.evaluate("() => document.querySelector('#f-aadhaar').dataset.raw")
            finally:
                await driver.close()
                await browser.close()
            return sent, before_display, restored, before_raw, raw_after

    sent, before_display, restored, before_raw, raw_after = asyncio.run(run())
    review = [e for e in sent if e["type"] == "review_images"][0]
    assert review["ok"] is True and [s["id"] for s in review["sections"]] == ["aadhaar"]
    assert base64.b64decode(review["sections"][0]["image"]).startswith(b"\xff\xd8\xff")
    assert restored == before_display
    assert before_raw == raw_after == SECRETS["#f-aadhaar"]


WEB = Path(__file__).resolve().parents[1] / "web"


def test_review_ui_is_ephemeral_and_wired_into_the_chat():
    review_js = (WEB / "review-shots.js").read_text()
    app_js = (WEB / "app.js").read_text()
    index = (WEB / "index.html").read_text()
    assert "review-shots.js" in index and "css/review-shots.css" in index
    assert 'case "review_images"' in app_js and "U.reviewShots.show(msg)" in app_js
    assert 'msg.action === "review_form"' in app_js
    # Ephemeral: pictures are never stored and never sent back over the socket.
    for forbidden in ("localStorage", "sessionStorage", "indexedDB", 'U.ws.send({ type: "review_images"'):
        assert forbidden not in review_js
    assert "createObjectURL" in review_js and "revokeObjectURL" in review_js
    assert "review-lightbox" in (WEB / "css/review-shots.css").read_text()


def test_review_card_enlarges_on_mobile_and_goes_stale_on_change(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    tiny_gif = "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="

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
            await page.goto(live_server)
            await page.wait_for_function("() => window.Udyam && window.Udyam.state.ws && window.Udyam.state.ws.readyState === 1")
            if await page.locator("#btn-lang-proceed").is_visible():
                await page.click("#btn-lang-proceed")
            emit = "(msg) => window.Udyam.ws.emit(msg)"
            await page.evaluate("window.Udyam.state.portalMode = 'browser'")
            image = {"type": "review_images", "ok": True, "generation": 3, "reason": "", "request": "old",
                     "sections": [{"id": "pan", "title": "PAN Verification", "mime": "image/gif", "image": tiny_gif}]}
            action = {"type": "portal_action", "action": "review_form", "request": "old"}
            await page.evaluate(emit, action)
            await page.evaluate("window.Udyam.reviewShots.invalidate()")  # A direct edit before the review arrives.
            await page.evaluate(emit, image)
            assert await page.locator(".review-img").count() == 0
            await page.evaluate(emit, {**action, "request": "new"})
            await page.evaluate(emit, image)
            assert await page.locator(".review-img").count() == 0
            await page.evaluate(emit, {**image, "request": "new"})
            card = page.locator(".review-card")
            shown = await card.is_visible() and await page.locator(".review-img").count() == 1
            await page.click(".review-thumb")
            enlarged = await page.locator(".review-lightbox-img").is_visible()
            await page.click(".review-lightbox-close")
            closed = await page.locator(".review-lightbox").count() == 0
            # Any later change to the form invalidates the pictures at once.
            await page.evaluate(emit, {"type": "portal_fill", "name": "business_name", "value": "Sunita Catering"})
            stale = "is-stale" in (await card.get_attribute("class") or "") and await page.locator(".review-img").count() == 0
            # Iframe fallback: no capture, a manual check instead.
            await page.evaluate("window.Udyam.state.portalMode = 'iframe'")
            await page.evaluate(emit, {"type": "portal_action", "action": "review_form"})
            manual = await page.locator(".review-card.is-stale").count() >= 0 and "Please check the form yourself" in await page.locator(".transcript").inner_text()
            await browser.close()
            return shown, enlarged, closed, stale, manual, errors

    shown, enlarged, closed, stale, manual, errors = asyncio.run(run())
    assert shown and enlarged and closed and stale and manual
    assert errors == []
