"""PORTAL_MODE=browser: the practice portal runs in a server-side Chromium (Playwright) per session.

The assistant's fills are real keystrokes and clicks (`page.type` with a small delay), streamed to the
owner as CDP screencast frames. The owner's own taps and keys on that picture come back as
`portal_input` and are dispatched with CDP `Input.*`, so the owner types the OTPs and presses Submit
themselves. The driver's own clicks go through `click()`, which refuses Submit, the confirm's OK and
Final Submit: only forwarded owner input can press those. If Chromium does not launch, or the server
already runs PORTAL_MAX_SESSIONS pages, the session uses the iframe portal. Nothing here is logged
except exception types.

Frames are paced the way bizki's live view does it (after vercel-labs/agent-browser): at most one frame
is with the phone at a time, the next goes only after the phone says it drew the last one, and never
more than FRAME_FPS a second. A slow phone gets fewer, fresher frames instead of a growing backlog.
Frames go as binary WebSocket messages (no base64), and the screencast stops while the portal is hidden.
"""

import asyncio
import base64
import json
import logging
import os
import re
import struct
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress

from .portal_review import capture_review
from .session import Send

LOG = logging.getLogger(__name__)
# Only the owner may press these. The driver never clicks them, whatever it is asked to do.
OWNER_ONLY = frozenset({"#btn-submit", "#btn-final-submit", "#confirm-ok"})
DRIVER_CLICKS = frozenset({"#btn-generate-otp"})
RADIOS = frozenset({"itr_filed", "gstin", "social_category", "gender", "divyang", "activity"})
SELECTS = frozenset({"organisation_type", "state", "district"})
# Filled by the page's own on-screen sequence (search + Add Activity) rather than by keystrokes here.
PAGE_FILLED = frozenset({"nic_code"})
# The field, or any input in its group, is disabled (the Aadhaar and PAN blocks lock once verified), or it
# already holds a value: a correction. Keystrokes would not replace a masked value (its focus handler puts the
# raw number back while the box is cleared), so the page sets it with its own fill.
LOCKED = "sel => { const el = document.querySelector(sel); return !!el && (el.matches(':disabled') || " \
    "!!el.querySelector(':disabled') || !!el.dataset.raw); }"
# The page's queue of fills and actions is empty, so every value sent so far is on the form.
IDLE = "() => !running && queue.length === 0"
# postMessage delivers on a later task. Resolve once this message has reached the page: its own listener was
# added first, so by then the fill or action is in the page's queue and IDLE can see it. A message that never
# arrives fails after POST_TIMEOUT_MS instead of holding every later job for this page.
POST_TIMEOUT_MS = 60_000


def post_js(ms: int) -> str:
    return """m => new Promise((resolve, reject) => {
  const key = JSON.stringify(m);
  const arrived = (event) => {
    if (event.source !== window || JSON.stringify(event.data) !== key) return;
    window.removeEventListener("message", arrived);
    clearTimeout(timer);
    resolve();
  };
  const timer = setTimeout(() => {
    window.removeEventListener("message", arrived);
    reject(new Error("The portal page did not receive the message."));
  }, __MS__);
  window.addEventListener("message", arrived);
  window.postMessage(m, location.origin);
})""".replace("__MS__", str(int(ms)))


POST = post_js(POST_TIMEOUT_MS)
IDLE_WAIT_MS = 15000
RELAYED = frozenset({
    "otp_sent", "otp_cleared", "otp_verified", "otp_rejected", "otp_unplaced", "final_otp_cleared",
    "pan_validated", "submit_state", "submitted",
})
TYPE_DELAY_MS = 35
KEYS = {
    "Backspace": 8, "Tab": 9, "Enter": 13, "Escape": 27, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39,
    "ArrowDown": 40, "Delete": 46,
}
MAX_TEXT = 64
# The owner types an OTP in the app; the practice page's atomic `placeOtp` checks the active challenge ticket
# before submitting (or posts `otp_unplaced` on a stale/inactive challenge). Never through the model, and never
# on the driver's own initiative (see click()).
OTP_BOXES = frozenset({"aadhaar", "final"})
# The owner's Resend OTP from the app's OTP sheet: the box's own button, pressed only while that box is open.
RESEND_BUTTONS = {"aadhaar": "#btn-resend-otp", "final": "#btn-resend-final-otp"}
VIEW_W, VIEW_H = (320, 1280), (480, 2000)
# Headless screencast frames come out at CSS-pixel size whatever the device scale, so render at 1x.
# Quality 45 keeps the portal's small print legible at about 35 KB a frame.
FRAME_QUALITY = 45
FRAME_FPS = 10
EVERY_NTH = 3  # Chromium encodes at most every third compositor frame (about 20 a second).
ACK_TIMEOUT = 5.0  # A lost ack never freezes the picture: resend after this long.
LAUNCH_RETRY_COOLDOWN = 10.0  # After a failed launch, Chromium is not tried again until this has passed.
FRAME_HEADER = struct.Struct(">III")  # width, height, scroll y; then the JPEG bytes.
LAUNCH_ARGS = (
    "--disable-dev-shm-usage",  # A small /dev/shm (64 MB in containers) crashes Chromium on big pages.
    "--disable-extensions", "--disable-background-networking", "--disable-sync", "--disable-default-apps",
    "--disable-component-update", "--no-first-run", "--mute-audio", "--disable-gpu",
)
# PORTAL_WINDOW=1: right of a phone-width app window on a 1728-point-wide laptop screen.
WINDOW_ARGS = ("--window-position=470,40", "--window-size=1250,1050")
SendBytes = Callable[[bytes], Awaitable[None]]


def portal_mode() -> str:
    return "browser" if os.getenv("PORTAL_MODE", "iframe").strip().lower() == "browser" else "iframe"


def portal_window() -> bool:
    """PORTAL_WINDOW=1 with browser mode: Chromium opens as its own window on the server's
    screen and fills the form there for everyone to watch. The phone keeps to the chat and gets no frames."""
    return portal_mode() == "browser" and os.getenv("PORTAL_WINDOW", "").strip() == "1"


def sandbox_choices() -> tuple[bool, ...]:
    """PORTAL_SANDBOX: 1 runs Chromium in its sandbox or not at all, 0 runs it without. Unset tries the sandbox
    first and goes without where the host does not allow one (as root, or in many containers)."""
    return {"1": (True,), "0": (False,)}.get(os.getenv("PORTAL_SANDBOX", "").strip(), (True, False))


def _typed_matches(name: str, value: str, raw: str) -> bool:
    """The raw value the page kept (after its blur normalizes masked and money boxes) is the value typed,
    the way that box keeps it. Only the page's own copy is compared; nothing about it leaves the driver."""
    if name in ("investment", "turnover"):
        digits = re.sub(r"\D", "", value)
        return bool(digits) and raw.strip() in (digits.lstrip("0") or "0", digits)
    if name == "aadhaar":
        return re.sub(r"\D", "", raw) == re.sub(r"\D", "", value)
    if name in ("pan", "ifsc"):
        return re.sub(r"[^A-Za-z0-9]", "", raw).upper() == re.sub(r"[^A-Za-z0-9]", "", value).upper()
    if name == "bank_account":
        return re.sub(r"\s", "", raw) == re.sub(r"\s", "", value)
    return raw.strip() == value.strip()


def max_sessions() -> int:
    try:
        return max(1, int(os.getenv("PORTAL_MAX_SESSIONS", "") or 4))
    except ValueError:
        return 4


class BrowserHost:
    """One Chromium for the process, started on the first browser-mode session. Each session gets its own
    context (about 60 MB); past PORTAL_MAX_SESSIONS the next session uses the iframe instead. A failed
    launch falls back to the iframe for that session, then Chromium is retried only after
    LAUNCH_RETRY_COOLDOWN, so a later session can recover without a restart and opens cannot loop."""

    def __init__(self, clock=time.monotonic, retry_cooldown: float = LAUNCH_RETRY_COOLDOWN):
        self.playwright = None
        self.browser = None
        self.clock = clock
        self.retry_cooldown = retry_cooldown
        self.retry_at = 0.0
        self.stopped = False
        self.lock = asyncio.Lock()
        self.active = 0

    def acquire(self) -> bool:
        if self.active >= max_sessions():
            return False
        self.active += 1
        return True

    def release(self) -> None:
        self.active = max(0, self.active - 1)

    async def _launch(self):
        from playwright.async_api import async_playwright

        self.playwright = await async_playwright().start()
        path = os.getenv("PORTAL_CHROMIUM", "").strip() or None
        proxy = os.getenv("PORTAL_PROXY", "").strip()  # Only where the server reaches the web via one.
        window = portal_window()
        choices = sandbox_choices()
        for sandbox in choices:
            try:
                browser = await self.playwright.chromium.launch(
                    executable_path=path, headless=not window, proxy={"server": proxy} if proxy else None,
                    args=list(LAUNCH_ARGS) + (list(WINDOW_ARGS) if window else []), chromium_sandbox=sandbox,
                    ignore_default_args=["--enable-automation"] if window else None,  # No "controlled by" bar.
                )
            except Exception:
                if sandbox == choices[-1]:
                    raise
                continue  # Usually a host that allows no sandbox. Anything else fails again below, and is raised.
            if not sandbox:
                LOG.warning("browser_sandbox_off: Chromium runs without its sandbox (see PORTAL_SANDBOX in README.md)")
            return browser

    async def get(self):
        async with self.lock:
            if self.stopped:
                return None
            if self.browser is not None and callable(getattr(self.browser, "is_connected", None)):
                if not self.browser.is_connected():
                    await self._discard()  # A disconnected Chromium is replaced at once, as before.
            if self.browser is not None:
                return self.browser
            if self.clock() < self.retry_at:
                return None
            try:
                self.browser = await self._launch()
            except asyncio.CancelledError:
                self.retry_at = self.clock() + self.retry_cooldown
                with suppress(Exception):
                    await asyncio.shield(self._discard())
                raise
            except Exception as exc:  # No Playwright or no Chromium: this session uses the iframe.
                LOG.info("browser_unavailable %s", type(exc).__name__)
                self.retry_at = self.clock() + self.retry_cooldown
                await self._discard()
                return None
            self.retry_at = 0.0
            return self.browser

    async def _discard(self) -> None:
        """Close and forget the browser and Playwright handles. The caller holds the lock (or is close())."""
        browser, self.browser = self.browser, None
        playwright, self.playwright = self.playwright, None
        with suppress(Exception):
            if browser is not None:
                await browser.close()
        with suppress(Exception):
            if playwright is not None:
                await playwright.stop()

    async def close(self) -> None:
        """Intentional shutdown: no later get() launches Chromium again. Idempotent."""
        async with self.lock:
            self.stopped = True
            await self._discard()


class FramePump:
    """Latest-frame-wins pacing between Chromium and the phone (see the module docstring)."""

    def __init__(self, send_bytes: SendBytes, fps: float = FRAME_FPS, clock=time.monotonic):
        self.send_bytes, self.fps, self.clock = send_bytes, fps, clock
        self.latest: bytes | None = None
        self.waiting = False  # A frame is with the phone and not drawn yet.
        self.last = -1e9
        self.timer: asyncio.Task | None = None
        self.lock = asyncio.Lock()

    async def offer(self, frame: bytes) -> None:
        self.latest = frame  # An older frame not yet sent is dropped: only the newest matters.
        await self.flush()

    async def drawn(self) -> None:
        self.waiting = False
        await self.flush()

    async def flush(self) -> None:
        async with self.lock:
            now = self.clock()
            if self.latest is None or (self.waiting and now - self.last < ACK_TIMEOUT):
                return
            gap = 1 / self.fps - (now - self.last)
            if gap > 0:
                if self.timer is None or self.timer.done():
                    self.timer = asyncio.create_task(self._later(gap))
                return
            frame, self.latest = self.latest, None
            self.waiting, self.last = True, now
        await self.send_bytes(frame)

    async def _later(self, gap: float) -> None:
        await asyncio.sleep(gap)
        self.timer = None
        await self.flush()

    def stop(self) -> None:
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None


class PortalJob(dict):
    """Only model tool jobs carry a stop flag. Never serialize it or retain the reply/audio."""

    def __init__(self, event: dict, interrupted: asyncio.Event, on_skip: Callable[[], None] | None = None):
        super().__init__(event)
        self.interrupted = interrupted
        self.on_skip = on_skip
        self.queued = False
        self.started = False
        self.skipped = False

    def start(self) -> bool:
        """Mark the job started unless its reply was already interrupted; run on_skip if skipped."""
        if self.interrupted.is_set():
            self.skip()
            return False
        self.started = True
        return True

    def skip(self) -> None:
        if self.started or self.skipped:
            return
        self.skipped = True
        if self.on_skip is not None:
            self.on_skip()


class PortalDriver:
    """One session's portal page: queued fills and actions, the screencast, and the owner's input."""

    def __init__(self, page, cdp, send: Send, context=None, send_bytes: SendBytes | None = None):
        self.page, self.cdp, self.send, self.context = page, cdp, send, context
        # Set by the socket: called with (fill id, taken) when this driver, or the page for a fill posted
        # to it, has finished one attempt. The id alone crosses back, never the value.
        self.fill_done: Callable[[str, bool], None] | None = None
        self.jobs: asyncio.Queue = asyncio.Queue()
        self.current: asyncio.Task | None = None
        self.worker = asyncio.create_task(self._work())
        self.size = (0, 0)
        self.pump = FramePump(send_bytes or self._no_bytes)
        self.frame_epoch = 0
        self.resetting = False
        self.frame_sync: int | None = None
        self.casting = False
        self.closed = False
        self._closing_task: asyncio.Task | None = None
        self.on_close: Callable[[], None] | None = None
        self.on_unexpected_close: Callable[[], None] | None = None
        self._browser = getattr(context, "browser", None) if context is not None else None
        self._review_generation = 0  # Bumped by every form change; a screenshot review made stale by one is withheld.
        self._disconnect_cb = lambda *_args: self._schedule_close()
        self._attach_close_listeners()

    def _attach_close_listeners(self) -> None:
        if hasattr(self.page, "on"):
            self.page.on("close", self._disconnect_cb)
        if self.context is not None and hasattr(self.context, "on"):
            self.context.on("close", self._disconnect_cb)
        if self._browser is not None and hasattr(self._browser, "on"):
            self._browser.on("disconnected", self._disconnect_cb)

    def _detach_close_listeners(self) -> None:
        for obj, event in ((self.page, "close"), (self.context, "close"), (self._browser, "disconnected")):
            if obj is not None and hasattr(obj, "remove_listener"):
                with suppress(Exception):
                    obj.remove_listener(event, self._disconnect_cb)

    def _page_closed(self) -> bool:
        if callable(getattr(self.page, "is_closed", None)) and self.page.is_closed():
            return True
        if self._browser is not None and callable(getattr(self._browser, "is_connected", None)):
            if not self._browser.is_connected():
                return True
        return False

    def _schedule_close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.casting = False
        self.pump.stop()
        self._detach_close_listeners()
        if self.worker is not asyncio.current_task():
            self.worker.cancel()
        if self._closing_task is None or self._closing_task.done():
            self._closing_task = asyncio.create_task(self._finish_unexpected_close())

    def side_tasks(self) -> tuple[asyncio.Task, ...]:
        """Tasks a subclass runs beside the fill worker. Every close stops them."""
        return ()

    async def _stop_side_tasks(self) -> None:
        for task in self.side_tasks():
            if task is not asyncio.current_task():
                task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await task

    async def _finish_unexpected_close(self) -> None:
        with suppress(asyncio.CancelledError, Exception):
            if self.worker is not asyncio.current_task():
                await self.worker
        await self._stop_side_tasks()
        with suppress(Exception):
            if self.context is not None:
                await asyncio.wait_for(self.context.close(), 5)
        if self.on_close is not None:
            self.on_close()
            self.on_close = None
        if self.on_unexpected_close is not None:
            self.on_unexpected_close()
            self.on_unexpected_close = None
        with suppress(Exception):
            await self.send({"type": "portal_closed"})

    @staticmethod
    async def _no_bytes(_frame: bytes) -> None:
        return None

    @classmethod
    async def open(cls, browser, base_url: str, send: Send, width: int = 412, height: int = 860,
                   send_bytes: SendBytes | None = None):
        if portal_window():  # The page takes the window's own size.
            context = await browser.new_context(no_viewport=True)
        else:
            context = await browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        try:
            driver = await cls.start(context, base_url, send, send_bytes)
        except BaseException:  # A timeout, a failed load or the session ending: the context must not outlive it.
            with suppress(Exception):
                await asyncio.shield(context.close())
            raise
        driver.size = (width, height)
        return driver

    @classmethod
    async def start(cls, context, base_url: str, send: Send, send_bytes: SendBytes | None):
        """Route, load and attach to the portal page in a fresh context."""
        origin = base_url.rstrip("/") + "/"

        async def same_origin_only(route):
            # The practice portal needs nothing from elsewhere; this also keeps the page from calling out.
            if route.request.url.startswith(origin):
                await route.continue_()
            else:
                await route.abort()

        await context.route("**/*", same_origin_only)
        page = await context.new_page()
        driver_ref: list = []

        async def relay(_source, data):
            if driver_ref and isinstance(data, dict):
                await driver_ref[0].relay(data)

        await page.expose_binding("udyamPortal", relay)
        await page.goto(f"{base_url}/portal/index.html", wait_until="load")
        if portal_window():
            await page.bring_to_front()
        cdp = await context.new_cdp_session(page)
        driver = cls(page, cdp, send, context, send_bytes)
        driver_ref.append(driver)
        return driver

    async def announce_submit_state(self) -> None:
        """The page reported whether Submit is unlocked while it loaded, before the phone knew it was in browser
        mode, so the review sheet never heard it. Once portal_mode is out: report it again."""
        try:
            await self.page.evaluate("() => { submitReady = null; updateSubmit(); }")
        except Exception:  # noqa: BLE001 (a closed page has nothing to report)
            LOG.debug("Could not re-announce the Submit state", exc_info=True)

    def _fill_done(self, fill_id: object, ok: bool) -> None:
        if isinstance(fill_id, str) and self.fill_done is not None:
            self.fill_done(fill_id, ok)

    # Portal → app: the page's events go to the browser, which handles them as it does the iframe's.
    async def relay(self, data: dict) -> None:
        if data.get("type") == "fill_applied":  # A fill posted to the page finished there: answer that attempt.
            self._fill_done(data.get("fill"), data.get("ok") is True)
        elif data.get("type") in RELAYED:
            self._review_generation += 1  # The form's state moved (OTP, PAN …): any earlier review is stale.
            await self.send({"type": "portal_relay", "data": json.loads(json.dumps(data))})

    async def start_screencast(self) -> None:
        """Call after the browser knows it is in browser mode, so the first frame is not dropped."""
        self.cdp.on("Page.screencastFrame", lambda params: asyncio.ensure_future(self._frame(params, self.frame_epoch)))
        await self._screencast()

    async def _screencast(self) -> None:
        width, height = self.size
        self.casting = True
        await self.cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": FRAME_QUALITY, "maxWidth": width, "maxHeight": height,
            "everyNthFrame": EVERY_NTH,
        })
        await self._snapshot()

    async def _snapshot(self) -> None:
        """Send a fresh picture even if Chromium skips the only repaint."""
        epoch = self.frame_epoch
        with suppress(Exception):
            shot = await self.cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": FRAME_QUALITY})
            scroll = await self.page.evaluate("() => Math.round(window.scrollY)")
            jpeg = base64.b64decode((shot or {}).get("data") or "", validate=True)
            if jpeg and epoch == self.frame_epoch and not self.resetting:
                await self.pump.offer(FRAME_HEADER.pack(*self.size, max(0, int(scroll or 0))) + jpeg)

    async def _frame(self, params: dict, epoch: int | None = None) -> None:
        if epoch is None:
            epoch = self.frame_epoch
        # Chromium is acked at once so it keeps a current picture; the pump decides what the phone gets.
        with suppress(Exception):
            await self.cdp.send("Page.screencastFrameAck", {"sessionId": params.get("sessionId")})
        if self.resetting or epoch != self.frame_epoch:
            return
        meta = params.get("metadata") or {}
        try:
            jpeg = base64.b64decode(params.get("data") or "", validate=True)
        except ValueError:
            return
        width = round(meta.get("deviceWidth") or self.size[0])
        height = round(meta.get("deviceHeight") or self.size[1])
        header = FRAME_HEADER.pack(max(0, width), max(0, height), max(0, round(meta.get("scrollOffsetY") or 0)))
        await self.pump.offer(header + jpeg)

    async def set_viewing(self, on: bool) -> None:
        """The portal tab is hidden: stop encoding frames nobody sees. Shown again: a fresh frame first."""
        if on:
            self.pump.waiting = False  # The phone asked for a picture: whatever was in flight is moot.
        if on and not self.casting:
            await self._screencast()
        elif on:
            await self._snapshot()
        elif not on and self.casting:
            self.casting = False
            self.pump.latest = None
            await self.cdp.send("Page.stopScreencast")

    async def repaint(self) -> None:
        """The phone is back after a drop: the picture it last got may be old, and it is not waiting on one."""
        if self.casting:
            self.pump.waiting = False
            await self._snapshot()

    # App → portal. Never blocks the turn: jobs run in order on the driver's own task.
    def enqueue(self, event: dict) -> None:
        if self.closed or self._page_closed():
            self._schedule_close()
            return
        if isinstance(event, PortalJob):
            event.queued = True
            if event.interrupted.is_set():
                event.skip()
                return
        if not (event.get("type") == "portal_action" and event.get("action") == "review_form"):
            self._review_generation += 1  # A fill, another action or a reset supersedes a review in progress.
        if event.get("type") == "portal_reset":
            self.frame_epoch += 1
            self.resetting = True
            self.frame_sync = None
            self.pump.latest = None
            # Discard queued fills/actions and cancel the running job so nothing pre-reset lands after Reset.
            while not self.jobs.empty():
                dropped = self.jobs.get_nowait()
                if dropped.get("type") == "portal_fill":
                    self._fill_done(dropped.get("fill"), False)
                self.jobs.task_done()
            if self.current is not None and not self.current.done():
                self.current.cancel()
        self.jobs.put_nowait(event)

    async def _start_job(self, event: dict) -> None:
        # Reject through the driver's normal failure path. Once started, finish the field intact.
        if isinstance(event, PortalJob) and not event.start():
            raise ValueError("Interrupted portal job")
        await self.apply(event)

    async def _work(self) -> None:
        while True:
            event = await self.jobs.get()
            self.current = asyncio.create_task(self._start_job(event))
            try:
                epoch = self.frame_epoch
                await self.current
                if event.get("type") == "portal_reset" and epoch == self.frame_epoch:
                    self.frame_epoch += 1  # Ignore captures started during the reset as well.
                    self.resetting = False
                    await self._confirm_frame_reset()
            except asyncio.CancelledError:
                if event.get("type") == "portal_fill":
                    self._fill_done(event.get("fill"), False)
                if asyncio.current_task().cancelling():
                    raise
            except Exception as exc:
                if event.get("type") == "portal_fill":
                    self._fill_done(event.get("fill"), False)
                LOG.info("portal_job_failed %s", type(exc).__name__)
                if event.get("type") == "portal_reset":
                    self._schedule_close()  # Do not resume displaying a form that failed to clear.
                    return  # The close task waits for this worker.
            finally:
                self.current = None
                self.jobs.task_done()

    async def apply(self, event: dict) -> None:
        # Keystrokes would look like a hand edit and invalidate the Demo's placeholder.
        if event.get("type") == "portal_fill" and event.get("demo") is True and event.get("name") == "mobile":
            await self.post({**event, "type": "fill"})
            return

        kind = event.get("type")
        if kind == "portal_fill":
            taken = await self.fill(str(event.get("name", "")), str(event.get("value", "")),
                                    event.get("revision"), event.get("fill"))
            if taken is not None:  # None: posted to the page, whose own acknowledgement answers the attempt.
                self._fill_done(event.get("fill"), taken)
        elif kind == "portal_action":
            if event.get("action") == "review_form":
                await self.review_form(event.get("request"))
            else:
                unit = event.get("unit")
                await self.action(str(event.get("action", "")), event.get("demo") is True,
                                  unit if isinstance(unit, dict) else None)
        elif kind == "portal_reset":
            await self.post({"type": "reset"})

    async def post(self, message: dict) -> None:
        """The portal's own message path (the same one the iframe gets). It cannot submit the form."""
        await self.page.evaluate(POST, message)

    async def click(self, selector: str) -> None:
        if selector in OWNER_ONLY or selector not in DRIVER_CLICKS:
            raise PermissionError("The driver may not press this button.")
        await self.page.click(selector)

    async def fill(self, name: str, value: str, revision: str | None = None, fill_id: object = None) -> bool | None:
        """Fill one field. True/False when this driver applied (or failed) it and can say so; None when the
        fill was posted to the page, which acknowledges it itself when its own queue reaches it."""
        message = {"type": "fill", "name": name, "value": value}
        if isinstance(fill_id, str):
            message["fill"] = fill_id
        if revision is not None:  # The value and its revision land in one queued page operation, as in the iframe.
            await self.post({**message, "revision": revision})
            return None
        selector = f"#f-{name}"
        visible = name not in PAGE_FILLED and await self.page.is_visible(selector)
        if not visible or await self.page.evaluate(LOCKED, selector):
            # A step the real site has not shown yet, the NIC block, a correction, or a field locked after
            # verification: the page sets the value itself, and a changed Aadhaar or PAN detail drops its OTP or
            # approval. Keystrokes into a locked field would wait out the timeout and leave the old value.
            await self.post(message)
            return None
        if name in RADIOS:
            radio = f'{selector} input[value="{value}"]'
            if not await self.page.is_visible(radio):
                await self.post(message)
                return None
            await self.page.check(radio)
            checked = await self.page.is_checked(radio)
            await self.page.evaluate("n => { if (typeof setTick === 'function') setTick(n, isFilled(n)); }", name)
            return checked is True
        if name in SELECTS:
            option = await self.page.evaluate(
                "([sel, v]) => { const w = v.trim().toLowerCase(); const o = Array.from(document.querySelector(sel).options)"
                ".find(o => o.value.toLowerCase() === w || o.text.toLowerCase() === w); return o ? o.value : ''; }",
                [selector, value],
            )
            if not option:  # Not in the list (another spelling of a district): the page adds it as an option.
                await self.post(message)
                return None
            await self.page.select_option(selector, value=option)
            picked = await self.page.evaluate(
                "sel => { const el = document.querySelector(sel); return el ? el.value : null; }", selector)
            await self.page.evaluate("n => { if (typeof setTick === 'function') setTick(n, isFilled(n)); }", name)
            return picked == option
        if await self.page.evaluate("([sel, v]) => { const m = document.querySelector(sel).maxLength; return m > 0 && v.length > m; }",
                                    [selector, value]):
            await self.post(message)  # Keystrokes would be cut off.
            return None
        await self.page.fill(selector, "")
        await self.page.type(selector, value, delay=TYPE_DELAY_MS)
        await self.page.press(selector, "Tab")
        raw = await self.page.evaluate(
            "sel => { const el = document.querySelector(sel); return el ? (el.dataset.raw ?? el.value) : null; }",
            selector)
        await self.page.evaluate("n => { if (typeof setTick === 'function') setTick(n, isFilled(n)); }", name)
        return isinstance(raw, str) and bool(raw.strip()) and _typed_matches(name, value, raw)

    async def review_form(self, request: str | None = None) -> None:
        """Masked section screenshots for the chat (practice portal only).

        Sent straight to the phone as ``review_images`` through the session's send: never to the
        model, never stored. ``capture_review`` fails closed (``ok`` false, no images) when the
        page is not the practice portal, masking cannot be verified, or the form changed while
        capturing; the phone then offers a manual check instead. No clicks happen here.
        """
        generation = self._review_generation
        shot = await capture_review(self.page, lambda: self._review_generation != generation or self.closed)
        await self.send({"type": "review_images", "generation": generation, "request": request, **shot})

    async def action(self, action: str, demo: bool, unit: dict | None = None) -> None:
        if action == "review_form":
            await self.review_form()
        elif action == "generate_otp" and not demo:
            # A correction just sent may still be in the page's queue (its own fill): press only once it has
            # landed, so the OTP is for the details on the form and the correction cannot cancel it. Still busy
            # after IDLE_WAIT_MS: the press goes in the same queue instead.
            try:
                await self.page.wait_for_function(IDLE, timeout=IDLE_WAIT_MS)
            except Exception as exc:
                LOG.info("portal_queue_busy %s", type(exc).__name__)
                await self.post({"type": "action", "action": action, "demo": False})
                return
            await self.click("#btn-generate-otp")
        elif action in ("generate_otp", "validate_pan", "add_plant"):
            await self.post({"type": "action", "action": action, "demo": demo})
        elif action == "add_other_plant" and unit:
            await self.post({"type": "action", "action": action, "demo": demo, "unit": unit})

    async def _confirm_frame_reset(self) -> None:
        # Either the driver or the phone may finish clearing first. Wait for both.
        if not self.resetting and self.frame_sync is not None:
            sync, self.frame_sync = self.frame_sync, None
            await self.send({"type": "portal_frame_ready", "sync": sync})

    # The owner's own taps and keys on the picture of the portal.
    async def owner_input(self, message: dict) -> None:
        if self.closed or self._page_closed():
            self._schedule_close()
            return
        if message.get("kind") not in ("ack", "view"):
            self._review_generation += 1  # The owner's own tap or key may change the form mid-review.
        kind = message.get("kind")
        num = lambda key, low, high: max(low, min(high, float(message.get(key) or 0)))  # noqa: E731
        if kind == "ack":  # The phone drew the last frame.
            await self.pump.drawn()
        elif kind == "view":
            await self.set_viewing(message.get("on") is True)
            if message.get("on") is False and type(message.get("sync")) is int:
                self.frame_sync = message["sync"]
                await self._confirm_frame_reset()
        elif kind == "click":
            x, y = num("x", 0, 4000), num("y", 0, 4000)
            await self.cdp.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
            for event in ("mousePressed", "mouseReleased"):
                await self.cdp.send("Input.dispatchMouseEvent",
                                    {"type": event, "x": x, "y": y, "button": "left", "clickCount": 1})
            if self.casting:  # A dialog on a still page may only repaint once between sampled frames.
                await self._snapshot()
        elif kind == "scroll":
            await self.cdp.send("Input.dispatchMouseEvent", {
                "type": "mouseWheel", "x": num("x", 0, 4000), "y": num("y", 0, 4000), "deltaX": 0,
                "deltaY": num("dy", -3000, 3000),
            })
        elif kind == "text" and isinstance(message.get("text"), str):
            await self.cdp.send("Input.insertText", {"text": message["text"][:MAX_TEXT]})
        elif kind == "otp" and message.get("box") in OTP_BOXES and re.fullmatch(r"\d{6}", str(message.get("value"))):
            ticket = message.get("ticket")
            await self.page.evaluate(
                "m => enqueue(() => placeOtp(m))",
                {"box": message["box"], "ticket": ticket if isinstance(ticket, str) else None, "value": str(message["value"])},
            )
        elif kind == "otp_resend" and message.get("box") in RESEND_BUTTONS:
            button = RESEND_BUTTONS[message["box"]]
            # Only while that box is open and not already resending: a second tap never waits on the socket.
            if await self.page.is_visible(button) and await self.page.is_enabled(button):
                await self.page.click(button, timeout=1000)
        elif kind == "key" and message.get("key") in KEYS:
            key, code = message["key"], KEYS[message["key"]]
            for event in ("rawKeyDown", "keyUp"):
                params = {"type": event, "key": key, "code": key, "windowsVirtualKeyCode": code}
                if key == "Enter" and event == "rawKeyDown":
                    params["text"] = "\r"
                await self.cdp.send("Input.dispatchKeyEvent", params)
        elif kind == "show_submit":  # The review sheet's "Looks right": Submit scrolls into view; nothing is pressed.
            await self.post({"type": "show_submit"})
            if self.casting:
                await self._snapshot()
        elif kind == "resize" and not portal_window():
            width, height = int(num("w", *VIEW_W)), int(num("h", *VIEW_H))
            if (width, height) != self.size:
                await self.page.set_viewport_size({"width": width, "height": height})
                self.size = (width, height)
                if self.casting:
                    await self.cdp.send("Page.stopScreencast")
                    await self._screencast()

    async def close(self) -> None:
        await self._stop_side_tasks()
        self.closed = True
        self.casting = False
        self._detach_close_listeners()
        self.pump.stop()
        self.on_unexpected_close = None
        if self._closing_task is not None and not self._closing_task.done():
            self._closing_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self._closing_task
        if self.on_close is not None:
            self.on_close()
            self.on_close = None
        self.worker.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await self.worker
        with suppress(Exception):
            if self.context is not None:
                await self.context.close()


async def open_driver(host: BrowserHost | None, base_url: str, send: Send, send_bytes: SendBytes | None = None,
                      kind: type[PortalDriver] = PortalDriver) -> PortalDriver | None:
    """A driver for this session, or None to use the iframe (not asked for, Chromium unavailable, or full).
    `kind` is PortalDriver for the practice portal, or official_portal.OfficialDriver for the real form."""
    if host is None or portal_mode() != "browser" or not host.acquire():
        return None
    driver = None
    try:
        browser = await asyncio.wait_for(host.get(), 30)
        if browser is not None:
            driver = await asyncio.wait_for(kind.open(browser, base_url, send, send_bytes=send_bytes), 45)
            driver.on_close = host.release  # The driver owns the slot from here.
    except Exception as exc:
        LOG.info("portal_driver_failed %s", type(exc).__name__)
    finally:  # Also when the session ends while Chromium is still starting.
        if driver is None:
            host.release()
    return driver
