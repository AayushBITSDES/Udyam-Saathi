"""Browser mode with a fake browser: the server-side portal driver, frame pacing, the owner-only Submit, and the
socket's routing to it. The form closing and reopening is in test_portal_reopen.py, a real Chromium in
test_browser_portal_chromium.py."""

import asyncio
import base64
from types import SimpleNamespace

import pytest

from app import main
from app.browser_portal import (
    FRAME_HEADER,
    OWNER_ONLY,
    BrowserHost,
    FramePump,
    PortalDriver,
    open_driver,
)
from app.fields import FIELDS
from app.official_portal import official_url
from tests.conftest import calls, function_call, has_fill, make_agent, say, send_turn

# ------------------------------------------------------------------------------------------------------------
# Phase F with a fake browser: fills go through the driver, the server can never press Submit, owner input is
# forwarded, and a failed launch falls back to the iframe portal.

class FakePage:
    def __init__(self, hidden=(), locked=()):
        self.hidden = set(hidden)
        self.locked = set(locked)
        self.log = []
        self.handlers = {}
        self.closed = False

    @property
    def url(self):  # Always on the configured official form.
        return official_url()

    def on(self, event, handler):
        self.handlers.setdefault(event, []).append(handler)

    def remove_listener(self, event, handler):
        if event in self.handlers:
            self.handlers[event] = [h for h in self.handlers[event] if h is not handler]

    def is_closed(self):
        return self.closed

    async def close(self):
        self.closed = True
        for handler in list(self.handlers.get("close", ())):
            handler(self)

    async def is_visible(self, selector):
        return not any(selector.startswith(h) for h in self.hidden)

    async def evaluate(self, script, arg=None):
        if ":disabled" in script:
            return arg in self.locked
        if "postMessage" in script:
            self.log.append(("post", arg))
        elif "options" in script:
            return arg[1]  # The option exists.
        elif "maxLength" in script:
            return False
        return None

    def __getattr__(self, name):
        async def record(*args, **kwargs):
            self.log.append((name, *args, *sorted(kwargs.items())))
        return record


class FakeCdp:
    def __init__(self):
        self.sent, self.handlers = [], {}

    def on(self, event, handler):
        self.handlers[event] = handler

    async def send(self, method, params=None):
        self.sent.append((method, params))


def driver_for(page, sent=None, frames=None):
    async def send(event):
        if sent is not None:
            sent.append(event)

    async def send_bytes(frame):
        if frames is not None:
            frames.append(frame)
    return PortalDriver(page, FakeCdp(), send, send_bytes=send_bytes)


def run(coro):
    return asyncio.run(coro)


def test_fills_are_keystrokes_radios_and_selects():
    async def go():
        page = FakePage()
        driver = driver_for(page)
        await driver.fill("business_name", "Sunita Catering")
        await driver.fill("gender", "Female")
        await driver.fill("state", "Maharashtra")
        await driver.fill("nic_code", "56210 Event catering")
        await driver.close()
        return page.log

    log = run(go())
    assert ("fill", "#f-business_name", "") in log
    assert ("type", "#f-business_name", "Sunita Catering", ("delay", 35)) in log
    assert ("press", "#f-business_name", "Tab") in log
    assert ("check", '#f-gender input[value="Female"]') in log
    assert ("select_option", "#f-state", ("value", "Maharashtra")) in log
    assert ("post", {"type": "fill", "name": "nic_code", "value": "56210 Event catering"}) in log


def test_a_locked_field_is_handed_to_the_page():
    async def go():
        page = FakePage(locked={"#f-pan_dob"})
        driver = driver_for(page)
        await driver.fill("pan_dob", "13/08/1986")
        await driver.close()
        return page.log

    log = run(go())
    assert ("post", {"type": "fill", "name": "pan_dob", "value": "13/08/1986"}) in log
    assert not any(entry[0] in ("fill", "type") for entry in log)


def test_a_field_in_a_step_not_shown_yet_is_handed_to_the_page():
    async def go():
        page = FakePage(hidden={"#f-mobile"})
        driver = driver_for(page)
        await driver.fill("mobile", "9876543210")
        await driver.close()
        return page.log

    log = run(go())
    assert ("post", {"type": "fill", "name": "mobile", "value": "9876543210"}) in log
    assert not [entry for entry in log if entry[0] == "type"]


def test_the_server_can_never_press_submit_ok_or_final_submit():
    async def go():
        page = FakePage()
        driver = driver_for(page)
        for name in FIELDS:
            await driver.fill(name, "x")
        for action in ("generate_otp", "validate_pan", "add_plant", "show_portal", "submit", "final_submit"):
            await driver.action(action, demo=False)
            await driver.action(action, demo=True)
        for event in ({"type": "portal_action", "action": "submit"}, {"type": "portal_fill", "name": "btn-submit"}):
            await driver.apply(event)
        refused = []
        for selector in (*OWNER_ONLY, "#btn-validate-pan", "#decl", "button"):
            with pytest.raises(PermissionError):
                await driver.click(selector)
            refused.append(selector)
        await driver.close()
        return page.log, refused

    log, refused = run(go())
    clicks = [entry[1] for entry in log if entry[0] == "click"]
    assert clicks == ["#btn-generate-otp"] and not set(clicks) & OWNER_ONLY
    posts = [entry[1] for entry in log if entry[0] == "post"]
    assert all(post["type"] in ("fill", "action", "reset") for post in posts)
    assert {post.get("action") for post in posts if post["type"] == "action"} <= {"generate_otp", "validate_pan", "add_plant"}
    assert set(OWNER_ONLY) <= set(refused)


def test_owner_input_is_forwarded_and_bounded():
    async def go():
        driver = driver_for(FakePage())
        await driver.owner_input({"kind": "click", "x": 120, "y": 9999})
        await driver.owner_input({"kind": "text", "text": "1" * 200})
        await driver.owner_input({"kind": "key", "key": "Enter"})
        await driver.owner_input({"kind": "key", "key": "F12"})
        await driver.owner_input({"kind": "eval", "js": "submit()"})
        await driver.owner_input({"kind": "resize", "w": 5000, "h": 100})
        await driver.close()
        return driver.cdp.sent, driver.page.log

    sent, log = run(go())
    mouse = [params for method, params in sent if method == "Input.dispatchMouseEvent"]
    assert [m["type"] for m in mouse] == ["mouseMoved", "mousePressed", "mouseReleased"]
    assert all(m["y"] == 4000 for m in mouse)
    assert ("Input.insertText", {"text": "1" * 64}) in sent
    assert [p["key"] for m, p in sent if m == "Input.dispatchKeyEvent"] == ["Enter", "Enter"]
    assert ("set_viewport_size", {"width": 1280, "height": 480}) in log


def jpeg(tag: bytes) -> dict:
    return {"data": base64.b64encode(tag).decode(), "metadata": {"deviceWidth": 400, "deviceHeight": 800,
                                                                  "scrollOffsetY": 120}}


def test_an_owner_click_refreshes_a_static_screencast_with_no_repaint_event(monkeypatch):
    async def go():
        frames = []
        driver = driver_for(FakePage(), frames=frames)
        driver.size = (400, 800)
        send = driver.cdp.send
        time = [0.0]
        driver.pump.clock = lambda: time[0]

        async def capture(method, params=None):
            await send(method, params)
            if method == "Page.captureScreenshot":
                released = any(p["type"] == "mouseReleased" for m, p in driver.cdp.sent
                               if m == "Input.dispatchMouseEvent")
                return jpeg(b"confirm" if released else b"form")

        monkeypatch.setattr(driver.cdp, "send", capture)
        await driver.start_screencast()
        await driver.owner_input({"kind": "click", "x": 100, "y": 200})
        assert [frame[12:] for frame in frames] == [b"form"]
        time[0] += 0.2
        await driver.owner_input({"kind": "ack"})
        await driver.set_viewing(False)
        await driver.owner_input({"kind": "click", "x": 100, "y": 200})
        await driver.close()
        assert [frame[12:] for frame in frames] == [b"form", b"confirm"]
        assert sum(method == "Page.captureScreenshot" for method, _ in driver.cdp.sent) == 2

    run(go())


def test_frames_are_binary_and_paced_by_the_phone():
    """One frame with the phone at a time; the newest waits for its ack; older unsent frames are dropped."""
    async def go():
        sent, frames = [], []
        driver = driver_for(FakePage(), sent, frames)
        driver.size = (400, 800)
        driver.pump.fps = 1000  # Pacing by acks only in this test.
        await driver.start_screencast()
        for number, tag in enumerate((b"one", b"two", b"three"), start=1):
            await driver._frame({**jpeg(tag), "sessionId": number})
        held = list(frames)
        await driver.owner_input({"kind": "ack"})
        await asyncio.sleep(0.01)  # The 1 ms frame slot.
        await driver.relay({"type": "otp_verified"})
        await driver.relay({"type": "fill", "name": "x"})
        await driver.close()
        return sent, frames, held, driver.cdp.sent

    sent, frames, held, cdp = run(go())
    assert held == [FRAME_HEADER.pack(400, 800, 120) + b"one"]  # two and three waited for the ack.
    assert frames == [*held, FRAME_HEADER.pack(400, 800, 120) + b"three"]  # two was overtaken.
    assert [p["sessionId"] for m, p in cdp if m == "Page.screencastFrameAck"] == [1, 2, 3]  # Chromium never waits.
    start = next(p for m, p in cdp if m == "Page.startScreencast")
    assert start["quality"] <= 50 and start["everyNthFrame"] >= 2
    assert sent == [{"type": "portal_relay", "data": {"type": "otp_verified"}}]


def test_frame_rate_is_capped_and_a_lost_ack_does_not_freeze_the_picture():
    async def go():
        frames, clock = [], [0.0]

        async def send_bytes(frame):
            frames.append(frame)

        pump = FramePump(send_bytes, fps=10, clock=lambda: clock[0])
        await pump.offer(b"a")
        await pump.drawn()
        clock[0] = 0.05
        await pump.offer(b"b")  # Too soon after "a": waits for its slot.
        early = list(frames)
        clock[0] = 0.2
        await pump.flush()
        clock[0] = 0.3
        await pump.offer(b"c")  # "b" was never acked...
        stuck = list(frames)
        clock[0] = 6.0
        await pump.offer(b"d")  # ...but after the timeout the newest goes anyway.
        pump.stop()
        return early, stuck, frames

    early, stuck, frames = run(go())
    assert early == [b"a"] and stuck == [b"a", b"b"] and frames == [b"a", b"b", b"d"]


def test_hidden_portal_stops_the_screencast_and_showing_it_restarts():
    async def go():
        driver = driver_for(FakePage(), frames=[])
        driver.size = (400, 800)
        await driver.start_screencast()
        await driver.owner_input({"kind": "view", "on": False})
        await driver.owner_input({"kind": "view", "on": False})
        await driver.owner_input({"kind": "resize", "w": 390, "h": 700})  # No restart while hidden.
        await driver.owner_input({"kind": "view", "on": True})
        await driver.close()
        return [m for m, _ in driver.cdp.sent if "Screencast" in m and "Ack" not in m]

    assert run(go()) == ["Page.startScreencast", "Page.stopScreencast", "Page.startScreencast"]


def test_reset_drops_queued_fills_and_cancels_the_running_one():
    class BlockedPage(FakePage):
        def __init__(self):
            super().__init__()
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def type(self, selector, text, **kwargs):
            self.log.append(("type_start", selector, text))
            if selector == "#f-name":
                self.started.set()
                await self.release.wait()
            self.log.append(("type_done", selector, text))

    async def go():
        page = BlockedPage()
        driver = driver_for(page)
        driver.enqueue({"type": "portal_fill", "name": "name", "value": "Sunita Devi"})
        await page.started.wait()
        driver.enqueue({"type": "portal_fill", "name": "business_name", "value": "Sunita Catering"})
        driver.enqueue({"type": "portal_reset"})
        page.release.set()
        await asyncio.wait_for(driver.jobs.join(), timeout=2.0)
        driver.enqueue({"type": "portal_fill", "name": "address_city", "value": "Pune"})
        await asyncio.wait_for(driver.jobs.join(), timeout=2.0)
        await driver.close()
        return page.log

    log = run(go())
    assert ("post", {"type": "reset"}) in log
    assert not any("#f-business_name" in str(entry) or "Sunita Catering" in str(entry) for entry in log)
    reset_at = log.index(("post", {"type": "reset"}))
    assert not any("Sunita Devi" in str(entry) for entry in log[reset_at + 1:])
    assert ("type_done", "#f-address_city", "Pune") in log[reset_at + 1:]


class FakeDriver:
    def __init__(self):
        self.jobs, self.inputs, self.closed = [], [], False

    async def start_screencast(self):
        self.jobs.append("screencast")

    def enqueue(self, event):
        self.jobs.append(event)

    async def owner_input(self, message):
        self.inputs.append(message)

    async def close(self):
        self.closed = True


def test_browser_mode_routes_fills_input_and_reset_to_the_driver(ws_client, monkeypatch):
    fake = FakeDriver()

    async def opened(host, base, send, send_bytes, kind=None):
        assert base.startswith("http://127.0.0.1:") and callable(send_bytes)
        return fake

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, _ = make_agent(calls(function_call("save_field", name="gender", value="Female")), say("ठीक है।"), say("Hi"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["config"]["portal"] == "browser"
        assert socket.receive_json() == {"type": "portal_mode", "mode": "browser"}
        events = send_turn(socket, "user_text", text="mahila")
        socket.send_json({"type": "portal_input", "kind": "click", "x": 10, "y": 20})
        socket.send_json({"type": "reset"})
        send_turn(socket, "user_text", text="Hello")  # Handled in order, so the reset went first.
    assert has_fill(events, "gender", "Female")  # The chat still hears of it.
    assert has_fill(fake.jobs, "gender", "Female")
    assert fake.inputs == [{"type": "portal_input", "kind": "click", "x": 10, "y": 20}]
    assert {"type": "portal_reset", "generation": 1} in fake.jobs and fake.closed and fake.jobs[0] == "screencast"


def test_a_reset_before_chromium_is_ready_keeps_the_new_conversations_fills(ws_client, monkeypatch):
    fake, launching, ready = FakeDriver(), asyncio.Event(), asyncio.Event()

    async def opened(host, base, send, send_bytes, kind=None):
        launching.set()
        await ready.wait()
        return fake

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, _ = make_agent(calls(function_call("save_field", name="gender", value="Female")), say("ठीक है।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        client.portal.call(launching.wait)
        try:
            socket.send_json({"type": "reset"})
            events = send_turn(socket, "user_text", text="Female")
            expected = next(e for e in events if e["type"] == "portal_fill" and e["name"] == "gender")
        finally:
            client.portal.call(ready.set)
        assert socket.receive_json() == {"type": "portal_mode", "mode": "browser"}
    assert expected in fake.jobs


class FakeBrowserHandle:
    def __init__(self):
        self.connected, self.closes = True, 0

    def is_connected(self):
        return self.connected

    async def close(self):
        self.closes += 1
        self.connected = False


class FakePlaywrightHandle:
    def __init__(self):
        self.stops = 0

    async def stop(self):
        self.stops += 1


class ScriptedHost(BrowserHost):
    """BrowserHost with scripted launches: each outcome is a browser to return or an exception to raise."""

    def __init__(self, outcomes, clock, cooldown=10.0):
        super().__init__(clock=clock, retry_cooldown=cooldown)
        self.outcomes, self.launches, self.handles = list(outcomes), 0, []

    async def _launch(self):
        self.launches += 1
        handle = FakePlaywrightHandle()
        self.handles.append(handle)
        self.playwright = handle
        await asyncio.sleep(0)  # Let a concurrent get() queue on the lock, as a real launch would.
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def test_a_failed_launch_is_retried_only_after_the_cooldown_and_cleans_up():
    async def go():
        now, browser = [100.0], FakeBrowserHandle()
        host = ScriptedHost([RuntimeError("no chromium"), browser], clock=lambda: now[0])
        assert await host.get() is None  # This session falls back; nothing is left half-started.
        assert host.launches == 1 and host.browser is None and host.playwright is None
        assert host.handles[0].stops == 1
        assert await asyncio.gather(host.get(), host.get()) == [None, None]  # No tight retry while cooling down.
        assert host.launches == 1
        now[0] += 9.0
        assert await host.get() is None and host.launches == 1
        now[0] += 1.0  # The cooldown has passed: a later open may launch again.
        assert await host.get() is browser and host.launches == 2
        assert await host.get() is browser and host.launches == 2  # The same browser, never a duplicate.
        assert host.handles[1].stops == 0
        await host.close()
        return host, browser

    host, browser = run(go())
    assert host.handles[1].stops == 1 and browser.closes == 1


class SandboxChromium:
    """A Chromium whose sandbox works, or not, as the host allows."""

    def __init__(self, allows):
        self.allows, self.tried = allows, []

    async def launch(self, *, chromium_sandbox, **_kwargs):
        self.tried.append(chromium_sandbox)
        if chromium_sandbox and not self.allows:
            raise RuntimeError("Chromium sandboxing failed!")
        return FakeBrowserHandle()


@pytest.mark.parametrize("setting, allows, tried, opens", [
    ("", True, [True], True),
    ("", False, [True, False], True),  # A host with no sandbox still gets the form, and a warning in the log.
    ("1", True, [True], True),
    ("1", False, [True], False),  # Required: the session uses the iframe instead.
    ("0", True, [False], True),
])
def test_chromium_runs_in_its_sandbox_where_the_host_allows_it(monkeypatch, caplog, setting, allows, tried, opens):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.setenv("PORTAL_SANDBOX", setting)
    chromium = SandboxChromium(allows)

    async def start():
        handle = FakePlaywrightHandle()
        handle.chromium = chromium
        return handle

    monkeypatch.setattr(playwright, "async_playwright", lambda: SimpleNamespace(start=start))

    async def go():
        host = BrowserHost()
        browser = await host.get()
        await host.close()
        return browser

    assert (run(go()) is not None) is opens and chromium.tried == tried
    assert ("browser_sandbox_off" in caplog.text) is (opens and tried[-1] is False)


def test_a_disconnected_browser_is_replaced_without_waiting_for_the_cooldown():
    async def go():
        first, second = FakeBrowserHandle(), FakeBrowserHandle()
        host = ScriptedHost([first, second], clock=lambda: 0.0)
        assert await host.get() is first
        first.connected = False
        assert await host.get() is second  # Replaced at once, as before the cooldown existed.
        assert host.launches == 2 and first.closes == 1 and host.handles[0].stops == 1
        assert await host.get() is second and host.launches == 2
        await host.close()
        return host

    host = run(go())
    assert host.handles[1].stops == 1


def test_concurrent_opens_share_one_browser_and_shutdown_stays_shut():
    async def go():
        now, browser = [0.0], FakeBrowserHandle()
        host = ScriptedHost([browser], clock=lambda: now[0])
        assert await asyncio.gather(host.get(), host.get()) == [browser, browser]
        assert host.launches == 1
        await host.close()
        await host.close()  # Idempotent.
        assert browser.closes == 1 and host.handles[0].stops == 1
        now[0] += 3600.0  # Even long after any cooldown, a shut-down host launches nothing.
        assert await host.get() is None and host.launches == 1 and host.browser is None
        return host

    run(go())


def test_a_cancelled_launch_cleans_up_and_waits_out_the_cooldown():
    async def go():
        now, browser = [0.0], FakeBrowserHandle()
        host = ScriptedHost([asyncio.CancelledError(), browser], clock=lambda: now[0])
        with pytest.raises(asyncio.CancelledError):
            await host.get()
        assert host.launches == 1 and host.handles[0].stops == 1
        assert host.browser is None and host.playwright is None
        assert await host.get() is None and host.launches == 1
        now[0] += 10.0
        assert await host.get() is browser and host.launches == 2
        await host.close()

    run(go())


def test_a_failed_launch_falls_back_to_the_iframe(ws_client, monkeypatch):
    class NoChromium(BrowserHost):
        async def get(self):
            self.failed = True
            return None

    monkeypatch.setenv("PORTAL_MODE", "browser")
    assert run(open_driver(NoChromium(), "http://127.0.0.1:3000", None)) is None
    monkeypatch.setattr(main, "open_driver", lambda host, base, send, frames, kind=None: open_driver(NoChromium(), base, send))
    agent, _ = make_agent(calls(function_call("save_field", name="gender", value="Male")), say("ठीक है।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        assert socket.receive_json() == {"type": "portal_mode", "mode": "iframe"}
        events = send_turn(socket, "user_text", text="purush")
    assert has_fill(events, "gender", "Male")


def test_iframe_is_the_default_and_sends_no_portal_mode(ws_client, monkeypatch):
    monkeypatch.delenv("PORTAL_MODE", raising=False)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["config"]["portal"] == "iframe"
        events = send_turn(socket, "user_text", text="Hello")
    assert "portal_mode" not in [event["type"] for event in events]
