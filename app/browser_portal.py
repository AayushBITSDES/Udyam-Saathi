"""PORTAL_MODE=browser: the practice portal runs in a server-side Chromium (Playwright) per session.

The assistant's fills are real keystrokes and clicks (`page.type` with a small delay), streamed to the
owner as CDP screencast frames (`portal_frame`). The owner's own taps and keys on that picture come
back as `portal_input` and are dispatched with CDP `Input.*`, so the owner types the OTPs and presses
Submit themselves. The driver's own clicks go through `click()`, which refuses Submit, the confirm's
OK and Final Submit: only forwarded owner input can press those. If Chromium does not launch, the
session falls back to the iframe portal. Nothing here is logged except exception types.
"""

import asyncio
import json
import logging
import os
from contextlib import suppress

from .session import Send

LOG = logging.getLogger(__name__)
# Only the owner may press these. The driver never clicks them, whatever it is asked to do.
OWNER_ONLY = frozenset({"#btn-submit", "#btn-final-submit", "#confirm-ok"})
DRIVER_CLICKS = frozenset({"#btn-generate-otp"})
RADIOS = frozenset({"itr_filed", "gstin", "social_category", "gender", "divyang", "activity"})
SELECTS = frozenset({"organisation_type", "state", "district"})
# Filled by the page's own on-screen sequence (search + Add Activity) rather than by keystrokes here.
PAGE_FILLED = frozenset({"nic_code"})
RELAYED = frozenset({"otp_sent", "otp_verified", "pan_validated", "submitted"})
TYPE_DELAY_MS = 35
KEYS = {
    "Backspace": 8, "Tab": 9, "Enter": 13, "Escape": 27, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39,
    "ArrowDown": 40, "Delete": 46,
}
MAX_TEXT = 64
VIEW_W, VIEW_H = (320, 1280), (480, 2000)


def portal_mode() -> str:
    return "browser" if os.getenv("PORTAL_MODE", "iframe").strip().lower() == "browser" else "iframe"


class BrowserHost:
    """One Chromium for the process, started on the first browser-mode session."""

    def __init__(self):
        self.playwright = None
        self.browser = None
        self.failed = False
        self.lock = asyncio.Lock()

    async def get(self):
        async with self.lock:
            if self.browser is None and not self.failed:
                try:
                    from playwright.async_api import async_playwright

                    self.playwright = await async_playwright().start()
                    path = os.getenv("PORTAL_CHROMIUM", "").strip() or None
                    self.browser = await self.playwright.chromium.launch(executable_path=path)
                except Exception as exc:  # No Playwright or no Chromium: every session uses the iframe.
                    LOG.info("browser_unavailable %s", type(exc).__name__)
                    self.failed = True
                    await self.close()
            return self.browser

    async def close(self) -> None:
        browser, self.browser = self.browser, None
        playwright, self.playwright = self.playwright, None
        with suppress(Exception):
            if browser is not None:
                await browser.close()
        with suppress(Exception):
            if playwright is not None:
                await playwright.stop()


class PortalDriver:
    """One session's portal page: queued fills and actions, the screencast, and the owner's input."""

    def __init__(self, page, cdp, send: Send, context=None):
        self.page, self.cdp, self.send, self.context = page, cdp, send, context
        self.jobs: asyncio.Queue = asyncio.Queue()
        self.worker = asyncio.create_task(self._work())
        self.size = (0, 0)

    @classmethod
    async def open(cls, browser, base_url: str, send: Send, width: int = 412, height: int = 860):
        context = await browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2)
        page = await context.new_page()
        driver_ref: list = []

        async def relay(_source, data):
            if driver_ref and isinstance(data, dict):
                await driver_ref[0].relay(data)

        await page.expose_binding("udyamPortal", relay)
        await page.goto(f"{base_url}/portal/index.html", wait_until="load")
        cdp = await context.new_cdp_session(page)
        driver = cls(page, cdp, send, context)
        driver.size = (width, height)
        driver_ref.append(driver)
        return driver

    # Portal → app: the page's events go to the browser, which handles them as it does the iframe's.
    async def relay(self, data: dict) -> None:
        if data.get("type") in RELAYED:
            await self.send({"type": "portal_relay", "data": json.loads(json.dumps(data))})

    async def start_screencast(self) -> None:
        """Call after the browser knows it is in browser mode, so the first frame is not dropped."""
        self.cdp.on("Page.screencastFrame", lambda params: asyncio.ensure_future(self._frame(params)))
        await self._screencast()

    async def _screencast(self) -> None:
        width, height = self.size
        await self.cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": 55, "maxWidth": width * 2, "maxHeight": height * 2, "everyNthFrame": 1,
        })

    async def _frame(self, params: dict) -> None:
        meta = params.get("metadata") or {}
        try:
            await self.send({
                "type": "portal_frame", "b64": params.get("data", ""),
                "w": round(meta.get("deviceWidth") or self.size[0]), "h": round(meta.get("deviceHeight") or self.size[1]),
                "y": round(meta.get("scrollOffsetY") or 0),
            })
        finally:
            with suppress(Exception):
                await self.cdp.send("Page.screencastFrameAck", {"sessionId": params.get("sessionId")})

    # App → portal. Never blocks the turn: jobs run in order on the driver's own task.
    def enqueue(self, event: dict) -> None:
        self.jobs.put_nowait(event)

    async def _work(self) -> None:
        while True:
            event = await self.jobs.get()
            try:
                await self.apply(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                LOG.info("portal_job_failed %s", type(exc).__name__)

    async def apply(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "portal_fill":
            await self.fill(str(event.get("name", "")), str(event.get("value", "")))
        elif kind == "portal_action":
            await self.action(str(event.get("action", "")), event.get("demo") is True)
        elif kind == "portal_reset":
            await self.post({"type": "reset"})

    async def post(self, message: dict) -> None:
        """The portal's own message path (the same one the iframe gets). It cannot submit the form."""
        await self.page.evaluate("m => window.postMessage(m, location.origin)", message)

    async def click(self, selector: str) -> None:
        if selector in OWNER_ONLY or selector not in DRIVER_CLICKS:
            raise PermissionError("The driver may not press this button.")
        await self.page.click(selector)

    async def fill(self, name: str, value: str) -> None:
        selector = f"#f-{name}"
        visible = name not in PAGE_FILLED and await self.page.is_visible(selector)
        if not visible:
            # A step the real site has not shown yet, or the NIC block: the page keeps the value itself.
            await self.post({"type": "fill", "name": name, "value": value})
            return
        if name in RADIOS:
            radio = f'{selector} input[value="{value}"]'
            if await self.page.is_visible(radio):
                await self.page.check(radio)
            else:
                await self.post({"type": "fill", "name": name, "value": value})
        elif name in SELECTS:
            option = await self.page.evaluate(
                "([sel, v]) => { const w = v.trim().toLowerCase(); const o = Array.from(document.querySelector(sel).options)"
                ".find(o => o.value.toLowerCase() === w || o.text.toLowerCase() === w); return o ? o.value : ''; }",
                [selector, value],
            )
            if option:
                await self.page.select_option(selector, value=option)
            else:  # Not in the list (another spelling of a district): the page adds it as an option.
                await self.post({"type": "fill", "name": name, "value": value})
        elif await self.page.evaluate("([sel, v]) => { const m = document.querySelector(sel).maxLength; return m > 0 && v.length > m; }",
                                      [selector, value]):
            await self.post({"type": "fill", "name": name, "value": value})  # Keystrokes would be cut off.
        else:
            await self.page.fill(selector, "")
            await self.page.type(selector, value, delay=TYPE_DELAY_MS)
            await self.page.press(selector, "Tab")
        await self.page.evaluate("n => { if (typeof setTick === 'function') setTick(n, isFilled(n)); }", name)

    async def action(self, action: str, demo: bool) -> None:
        if action == "generate_otp" and not demo:
            await self.click("#btn-generate-otp")
        elif action in ("generate_otp", "validate_pan", "add_plant"):
            await self.post({"type": "action", "action": action, "demo": demo})

    # The owner's own taps and keys on the picture of the portal.
    async def owner_input(self, message: dict) -> None:
        kind = message.get("kind")
        num = lambda key, low, high: max(low, min(high, float(message.get(key) or 0)))  # noqa: E731
        if kind == "click":
            x, y = num("x", 0, 4000), num("y", 0, 4000)
            for event in ("mousePressed", "mouseReleased"):
                await self.cdp.send("Input.dispatchMouseEvent",
                                    {"type": event, "x": x, "y": y, "button": "left", "clickCount": 1})
        elif kind == "scroll":
            await self.cdp.send("Input.dispatchMouseEvent", {
                "type": "mouseWheel", "x": num("x", 0, 4000), "y": num("y", 0, 4000), "deltaX": 0,
                "deltaY": num("dy", -3000, 3000),
            })
        elif kind == "text" and isinstance(message.get("text"), str):
            await self.cdp.send("Input.insertText", {"text": message["text"][:MAX_TEXT]})
        elif kind == "key" and message.get("key") in KEYS:
            key, code = message["key"], KEYS[message["key"]]
            for event in ("rawKeyDown", "keyUp"):
                params = {"type": event, "key": key, "code": key, "windowsVirtualKeyCode": code}
                if key == "Enter" and event == "rawKeyDown":
                    params["text"] = "\r"
                await self.cdp.send("Input.dispatchKeyEvent", params)
        elif kind == "resize":
            width, height = int(num("w", *VIEW_W)), int(num("h", *VIEW_H))
            if (width, height) != self.size:
                await self.page.set_viewport_size({"width": width, "height": height})
                self.size = (width, height)
                await self.cdp.send("Page.stopScreencast")
                await self._screencast()

    async def close(self) -> None:
        self.worker.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await self.worker
        with suppress(Exception):
            if self.context is not None:
                await self.context.close()


async def open_driver(host: BrowserHost | None, base_url: str, send: Send) -> PortalDriver | None:
    """A driver for this session, or None to use the iframe (not asked for, or Chromium unavailable)."""
    if host is None or portal_mode() != "browser":
        return None
    try:
        browser = await asyncio.wait_for(host.get(), 30)
        if browser is None:
            return None
        return await asyncio.wait_for(PortalDriver.open(browser, base_url, send), 20)
    except Exception as exc:
        LOG.info("portal_driver_failed %s", type(exc).__name__)
        return None
