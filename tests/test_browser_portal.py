"""Browser mode: the server-side Chromium portal, frame pacing, the owner-only Submit, and (when Playwright
and a Chromium are installed) the same flow against a real browser."""

import asyncio
import base64
from contextlib import suppress
import os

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
from app.session import Fact, Session
from app.tools import ToolRunner
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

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


def test_sessions_past_the_cap_use_the_iframe(monkeypatch):
    class Host(BrowserHost):
        async def get(self):
            return object()

    async def fake_open(browser, base, send, send_bytes=None):
        return PortalDriver(FakePage(), FakeCdp(), send)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_MAX_SESSIONS", "2")
    monkeypatch.setattr(PortalDriver, "open", staticmethod(fake_open))

    async def go():
        host = Host()
        first = await open_driver(host, "http://x", None)
        second = await open_driver(host, "http://x", None)
        third = await open_driver(host, "http://x", None)
        await first.close()
        fourth = await open_driver(host, "http://x", None)
        for driver in (second, fourth):
            await driver.close()
        return first, second, third, fourth, host.active

    first, second, third, fourth, active = run(go())
    assert first and second and third is None and fourth and active == 0


def test_a_session_that_ends_while_chromium_starts_frees_its_slot(monkeypatch):
    class Slow(BrowserHost):
        async def get(self):
            await asyncio.sleep(60)

    monkeypatch.setenv("PORTAL_MODE", "browser")

    async def go():
        host = Slow()
        for _ in range(6):
            opening = asyncio.create_task(open_driver(host, "http://x", None))
            await asyncio.sleep(0)
            opening.cancel()
            with pytest.raises(asyncio.CancelledError):
                await opening
        return host.active

    assert run(go()) == 0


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
    assert {"type": "portal_fill", "name": "gender", "value": "Female"} in events  # The chat still hears of it.
    assert {"type": "portal_fill", "name": "gender", "value": "Female"} in fake.jobs
    assert fake.inputs == [{"type": "portal_input", "kind": "click", "x": 10, "y": 20}]
    assert {"type": "portal_reset"} in fake.jobs and fake.closed and fake.jobs[0] == "screencast"


def test_a_reset_before_chromium_is_ready_drops_the_old_fills(ws_client, monkeypatch):
    fake, ready = FakeDriver(), asyncio.Event()

    async def opened(host, base, send, send_bytes, kind=None):
        await ready.wait()
        return fake

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, _ = make_agent(calls(function_call("save_field", name="gender", value="Female")), say("ठीक है।"), say("Hi"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text="mahila")
        socket.send_json({"type": "reset"})
        send_turn(socket, "user_text", text="Hello")
        client.portal.call(ready.set)
        assert socket.receive_json() == {"type": "portal_mode", "mode": "browser"}
    assert not [job for job in fake.jobs if isinstance(job, dict) and job["type"] == "portal_fill"]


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
    assert {"type": "portal_fill", "name": "gender", "value": "Male"} in events


def test_iframe_is_the_default_and_sends_no_portal_mode(ws_client, monkeypatch):
    monkeypatch.delenv("PORTAL_MODE", raising=False)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["config"]["portal"] == "iframe"
        events = send_turn(socket, "user_text", text="Hello")
    assert "portal_mode" not in [event["type"] for event in events]


def test_closed_page_stops_worker_and_tells_the_owner():
    async def go():
        page = FakePage()
        sent = []
        driver = driver_for(page, sent)
        await page.close()
        await asyncio.sleep(0.02)
        driver.enqueue({"type": "portal_fill", "name": "name", "value": "Sunita Devi"})
        await asyncio.sleep(0.02)
        worker_done = driver.worker.done()
        await driver.close()
        return sent, page.log, worker_done

    sent, log, worker_done = run(go())
    assert {"type": "portal_closed"} in sent
    assert log == []
    assert worker_done


def test_context_and_browser_disconnect_notify_and_relaunch():
    class FakeContext:
        def __init__(self, browser):
            self.browser = browser
            self.handlers = {}
            self.closed = False

        def on(self, event, handler):
            self.handlers.setdefault(event, []).append(handler)

        def remove_listener(self, event, handler):
            if event in self.handlers:
                self.handlers[event] = [h for h in self.handlers[event] if h is not handler]

        async def close(self):
            self.closed = True

    class FakeBrowser:
        def __init__(self):
            self.handlers = {}
            self.connected = True

        def on(self, event, handler):
            self.handlers.setdefault(event, []).append(handler)

        def remove_listener(self, event, handler):
            if event in self.handlers:
                self.handlers[event] = [h for h in self.handlers[event] if h is not handler]

        def is_connected(self):
            return self.connected

        async def close(self):
            self.connected = False

        def disconnect(self):
            self.connected = False
            for handler in list(self.handlers.get("disconnected", ())):
                handler(self)

    async def go():
        sent = []

        async def send(event):
            sent.append(event)

        browser = FakeBrowser()
        ctx = FakeContext(browser)
        driver = PortalDriver(FakePage(), FakeCdp(), send, context=ctx)
        browser.disconnect()
        await asyncio.sleep(0.02)
        driver.enqueue({"type": "portal_fill", "name": "name", "value": "Sunita Devi"})
        await asyncio.sleep(0.02)
        return sent, ctx.closed, driver.worker.done()

    sent, ctx_closed, worker_done = run(go())
    assert sent == [{"type": "portal_closed"}]
    assert ctx_closed and worker_done


def test_reopen_refills_confirmed_values_only_and_clears_otp_and_pan(ws_client, monkeypatch):
    import base64
    from tests.conftest import ScriptedSpeech

    pages = [FakePage(), FakePage()]
    drivers = []

    async def fake_open(host, base, send, send_bytes, kind=None):
        page = pages.pop(0)
        driver = PortalDriver(page, FakeCdp(), send, send_bytes=send_bytes)
        drivers.append(driver)
        return driver

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", fake_open)
    speech = ScriptedSpeech(fields={"pan": "ABCDE1234F"})
    agent, _ = make_agent(
        calls(function_call("fill_portal", names=["aadhaar"])), say("Enter name."),
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])), say("Check name?"),
        calls(function_call("confirm_fields", names=["name"])), say("Enter gender."),
        calls(function_call("save_field", name="gender", value="Female")), say("Saved gender."),
        calls(function_call("save_field", name="business_name", value="Sunita Catering")), say("Check business?"),
        say("Check PAN from photo."),
        say("OTP done."),
        say("PAN done."),
        say("Checking."),
        calls(function_call("portal_action", action="generate_otp")), say("Enter OTP again."),
    )
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()  # hello
        assert socket.receive_json() == {"type": "portal_mode", "mode": "browser"}
        events = send_turn(socket, "secure_value", kind="aadhaar", value="234567890124")
        cards = send_turn(socket, "user_text", text="Sunita Devi")
        card_id = next(e["id"] for e in cards if e["type"] == "readback")
        events += send_turn(socket, "user_text", text="haan sahi hai", card=card_id)
        send_turn(socket, "user_text", text="mahila")  # Confirms gender via NO_CARD owner turn.
        send_turn(socket, "user_text", text="Sunita Catering")  # Pending regular field.
        send_turn(socket, "document", kind="pan", b64=base64.b64encode(b"img").decode(), mime="image/jpeg")  # Pending vault.
        # The portal verifies the OTP for the Aadhaar details it was sent for (their identity revisions).
        revision = {e["name"]: e["revision"] for e in events if e["type"] == "portal_fill" and "revision" in e}
        send_turn(socket, "portal_event", event="otp_verified", revision=revision)
        send_turn(socket, "portal_event", event="pan_validated", ok=True)

        client.portal.call(drivers[0].page.close)
        client.portal.call(asyncio.sleep, 0.05)
        after_close = send_turn(socket, "user_text", text="check")
        assert {"type": "portal_closed"} in after_close

        socket.send_json({"type": "portal_reopen"})
        reopen_events = []
        while len(reopen_events) < 4:
            reopen_events.append(socket.receive_json())
        client.portal.call(asyncio.sleep, 0.05)

        turn_events = send_turn(socket, "user_text", text="ab kya karein")

    assert reopen_events[0] == {"type": "portal_mode", "mode": "browser"}
    refilled = {(e["name"], e["value"]) for e in reopen_events if e["type"] == "portal_fill"}
    assert refilled == {("name", "Sunita Devi"), ("gender", "Female"), ("aadhaar", "234567890124")}
    assert any("gender" in str(entry) and "Female" in str(entry) for entry in drivers[1].page.log)
    assert not any("business_name" in str(entry) or "ABCDE1234F" in str(entry) for entry in drivers[1].page.log)
    ai_view = next(e["text"] for e in turn_events if e["type"] == "ai_view")
    assert "Aadhaar OTP verification and PAN validation have to be done again" in ai_view
    assert {"type": "portal_action", "action": "generate_otp"} in turn_events


def test_reopen_falls_back_to_iframe_when_launch_fails(ws_client, monkeypatch):
    first_page = FakePage()
    calls_count = [0]

    async def fake_open(host, base, send, send_bytes, kind=None):
        calls_count[0] += 1
        if calls_count[0] == 1:
            return PortalDriver(first_page, FakeCdp(), send, send_bytes=send_bytes)
        return None

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", fake_open)
    agent, _ = make_agent(
        calls(function_call("save_field", name="gender", value="Male")), say("ठीक है।"),
        say("Checking."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        assert socket.receive_json() == {"type": "portal_mode", "mode": "browser"}
        send_turn(socket, "user_text", text="purush")
        client.portal.call(first_page.close)
        client.portal.call(asyncio.sleep, 0.05)
        assert {"type": "portal_closed"} in send_turn(socket, "user_text", text="check")
        socket.send_json({"type": "portal_reopen"})
        mode = socket.receive_json()
        fill = socket.receive_json()
    assert mode == {"type": "portal_mode", "mode": "iframe"}
    assert fill == {"type": "portal_fill", "name": "gender", "value": "Male"}


def test_details_confirmed_on_one_kind_of_form_never_fill_the_other(ws_client, monkeypatch):
    class Official(PortalDriver):
        report = moved = None

        def on_origin(self):
            return True

    first_page = FakePage()

    async def fake_open(host, base, send, send_bytes, kind=None):  # The official form opens once, then fails.
        return None if first_page.closed else Official(first_page, FakeCdp(), send, send_bytes=send_bytes)

    modes, modes_at_recheck = [], []
    send_json, recheck_all = main.WebSocket.send_json, main.Session.recheck_all

    async def counted_send(socket, data, mode="text"):
        modes.extend([data["type"]] if data.get("type") == "portal_mode" else [])
        await send_json(socket, data, mode)

    def counted_recheck(session):
        modes_at_recheck.append(len(modes))
        recheck_all(session)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "OfficialDriver", Official)
    monkeypatch.setattr(main, "open_driver", fake_open)
    monkeypatch.setattr(main.WebSocket, "send_json", counted_send)
    monkeypatch.setattr(main.Session, "recheck_all", counted_recheck)
    agent, responses = make_agent(
        say("Got it."), say("Checking."), calls(function_call("fill_portal", names=["aadhaar"])), say("OK."),
        calls(function_call("read_back", names=["aadhaar"])), say("Please check."), say("Filled."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        mode = socket.receive_json()
        assert mode == {"type": "portal_mode", "mode": "browser", "target": "official", "hostname": mode["hostname"]}
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": mode["hostname"]})
        send_turn(socket, "secure_value", kind="aadhaar", value="234567890124")
        client.portal.call(first_page.close)
        client.portal.call(asyncio.sleep, 0.05)
        assert {"type": "portal_closed"} in send_turn(socket, "user_text", text="check")
        socket.send_json({"type": "portal_reopen"})
        assert socket.receive_json() == {"type": "portal_mode", "mode": "iframe"}
        after = send_turn(socket, "user_text", text="ab kya")  # Neither the refill nor a later fill_portal.
        refused = str(responses.calls[-1]["input"][-1])
        card = next(e for e in send_turn(socket, "user_text", text="check it") if e["type"] == "readback")
        rechecked = send_turn(socket, "readback_yes", card=card["id"])  # A fresh check fills the new form.
    assert not [event for event in after if event["type"] == "portal_fill"]
    assert "needs the owner's check" in refused
    assert any(e["type"] == "portal_fill" and (e["name"], e["value"]) == ("aadhaar", "234567890124") for e in rechecked)
    assert modes_at_recheck == [1]  # Rechecked before the phone hears of the new form, so no fill slips between.


def test_a_reopen_waits_for_a_confirmation_under_way(ws_client, monkeypatch):
    first_page, resume = FakePage(), asyncio.Event()
    send_json = main.WebSocket.send_json

    async def paused_send(socket, data, mode="text"):  # The card's first field is confirmed, then the turn waits.
        await send_json(socket, data, mode)
        if data.get("type") == "field" and data.get("name") == "name" and data.get("status") == "confirmed":
            await resume.wait()

    async def fake_open(host, base, send, send_bytes, kind=None):  # The official form opens once, then fails.
        return None if first_page.closed else main.OfficialDriver(first_page, FakeCdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setattr(main, "open_driver", fake_open)
    monkeypatch.setattr(main.WebSocket, "send_json", paused_send)
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name", "aadhaar"])),
        say("Please check."), say("Okay."), say("Next."),
    )
    with ws_client(agent, ScriptedSpeech(fields={"aadhaar": "234567890124"})) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        mode = socket.receive_json()
        assert mode["target"] == "official"
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": mode["hostname"]})
        events = send_turn(socket, "document", kind="aadhaar", mime="image/png", b64="AAAA")
        card = next(event for event in events if event["type"] == "readback")
        socket.send_json({"type": "readback_yes", "card": card["id"]})
        while socket.receive_json().get("status") != "confirmed":
            pass
        client.portal.call(first_page.close)
        assert socket.receive_json() == {"type": "portal_closed"}
        socket.send_json({"type": "portal_reopen"})  # Pressed while the confirmation is still under way.
        client.portal.call(resume.set)
        while socket.receive_json() != {"type": "portal_mode", "mode": "iframe"}:
            pass
        socket.send_json({"type": "portal_ready", "target": "practice"})  # The phone acknowledges the new form.
        after = send_turn(socket, "user_text", text="ab kya")  # Queued behind the reopen, so it has finished.
    assert not [event for event in after if event["type"] == "portal_fill"]


def test_a_reset_waits_for_a_form_still_opening(ws_client, monkeypatch):
    first_page, launching, launch = FakePage(), asyncio.Event(), asyncio.Event()

    async def fake_open(host, base, send, send_bytes, kind=None):  # The official form opens once, then fails slowly.
        if first_page.closed:
            launching.set()
            await launch.wait()
            return None
        return main.OfficialDriver(first_page, FakeCdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setattr(main, "open_driver", fake_open)
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name", "aadhaar"])),
        say("Please check."),
    )
    with ws_client(agent, ScriptedSpeech(fields={"aadhaar": "234567890124"})) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        mode = socket.receive_json()
        assert mode["target"] == "official"
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": mode["hostname"]})
        client.portal.call(first_page.close)
        assert socket.receive_json() == {"type": "portal_closed"}
        socket.send_json({"type": "portal_reopen"})
        client.portal.call(launching.wait)
        document = {"type": "document", "kind": "aadhaar", "mime": "image/png", "b64": "AAAA"}
        socket.send_json({"type": "reset"})
        socket.send_json(document)  # Before the new form is known: refused, never carded for the old one.
        client.portal.call(asyncio.sleep, 0.05)  # Time for a turn that did not wait to reach its card.
        client.portal.call(launch.set)
        seen = []
        while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
            seen.append(event["type"])
            if event["type"] == "portal_mode":
                socket.send_json({"type": "portal_ready", "target": "practice"})
                socket.send_json(document)
    assert seen.index("error") < seen.index("portal_mode") < seen.index("readback")  # The card is for the open form.


def test_a_reset_during_reopen_does_not_refill_the_old_session(ws_client, monkeypatch):
    first_page, launching, launch, reset_seen = FakePage(), asyncio.Event(), asyncio.Event(), asyncio.Event()
    stop = main.Listener.stop

    async def saw_reset(self, notify=True):
        if not notify:
            reset_seen.set()
        return await stop(self, notify=notify)

    async def fake_open(host, base, send, send_bytes, kind=None):  # Practice browser opens once, then falls back.
        if first_page.closed:
            launching.set()
            await launch.wait()
            return None
        return main.PortalDriver(first_page, FakeCdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "practice")
    monkeypatch.setattr(main, "open_driver", fake_open)
    monkeypatch.setattr(main.Listener, "stop", saw_reset)
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."), say("Okay."), say("Hi."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        assert socket.receive_json() == {"type": "portal_mode", "mode": "browser"}
        events = send_turn(socket, "user_text", text="Sunita Devi")
        card = next(event for event in events if event["type"] == "readback")
        assert any(event.get("type") == "portal_fill" for event in send_turn(socket, "readback_yes", card=card["id"]))
        client.portal.call(first_page.close)
        assert socket.receive_json() == {"type": "portal_closed"}
        socket.send_json({"type": "portal_reopen"})
        client.portal.call(launching.wait)
        socket.send_json({"type": "reset"})
        client.portal.call(reset_seen.wait)
        client.portal.call(launch.set)
        assert socket.receive_json() == {"type": "portal_mode", "mode": "iframe"}
        after = send_turn(socket, "user_text", text="hello")
    assert not [event for event in after if event["type"] == "portal_fill"]


def test_a_fill_under_way_stops_when_the_form_changes_kind():
    session = Session()
    session.facts["business_name"] = Fact("Sunita Catering", "confirmed")
    session.store_vault("aadhaar", "234567890124")
    sent = []

    async def send(event):
        sent.append(event)
        session.recheck_all()  # The owner reopens on the other kind of form while this fill is on its way.

    reply = asyncio.run(ToolRunner(session, send).run("fill_portal", {"names": ["business_name", "aadhaar"]}))
    assert [event["name"] for event in sent if event["type"] == "portal_fill"] == ["business_name"]
    assert "aadhaar" not in session.filled and "Not sent" in reply


# ------------------------------------------------------------------------------------------------------------
# Phase F against a real Chromium: keystroke fills, the owner's forwarded taps, and Submit guarded. Skipped
# unless Python Playwright and a Chromium are installed (not in CI). Locally: pip install -r requirements-
# browser.txt && playwright install chromium (or set PORTAL_CHROMIUM)

PAN_FIELDS = [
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


async def centre(page, selector):
    box = await page.locator(selector).bounding_box()
    return {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}


async def tap(driver, page, selector):
    await page.locator(selector).scroll_into_view_if_needed()
    await driver.owner_input({"kind": "click", **await centre(page, selector)})


def test_real_chromium_fills_by_keystroke_and_only_the_owner_submits(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    server = live_server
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
            for bad in ({"box": "aadhaar", "value": "12345"}, {"box": "submit", "value": "123456"}):
                await driver.owner_input({"kind": "otp", **bad})  # Ignored: not 6 digits, or not an OTP box.
            assert await page.input_value("#otp") == ""
            # Typed in the app's OTP sheet: the server types it into the form and presses Validate.
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "value": "482913"})
            await page.wait_for_selector("#sec-pan:not([hidden])")
            for name, value in PAN_FIELDS:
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
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_function("document.getElementById('confirm-text').textContent.includes('get the final OTP?')")
            assert await page.is_hidden("#final-otp-box")
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_selector("#final-otp-box:not([hidden])")
            await driver.owner_input({"kind": "otp", "box": "final", "value": "907153"})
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
    boxes = [event["data"].get("box") for event in sent if event["type"] == "portal_relay"
             and event["data"]["type"] == "otp_sent"]
    assert boxes == ["aadhaar", "final"]
    assert len(frames) >= 2 and all(frame[12:14] == b"\xff\xd8" for frame in frames)  # JPEGs behind the header.


def test_real_chromium_applies_a_pan_correction_before_validating_again(live_server, monkeypatch):
    """PAN fields lock once validated. A correction still reaches the form (through the page's own fill),
    clears the approval, and the next validation checks the corrected value."""
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async def send_bytes(_frame):
            return None

        def answers():
            return [e["data"].get("ok") for e in sent
                    if e["type"] == "portal_relay" and e["data"]["type"] == "pan_validated"]

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send, send_bytes=send_bytes)
            page = driver.page
            page.set_default_timeout(3000)
            await driver.fill("aadhaar", "234567890124")
            await driver.fill("name", "Sunita Devi")
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "value": "482913"})
            await page.wait_for_selector("#sec-pan:not([hidden])")
            for name, value in PAN_FIELDS:
                await driver.fill(name, value)
            await driver.action("validate_pan", demo=False)
            await page.wait_for_selector("#sec-rest:not([hidden])", timeout=10000)
            assert await page.is_disabled("#f-pan_dob")  # Locked once validated.
            await driver.fill("pan_dob", "13/08/1986")  # The correction.
            await page.wait_for_function("document.getElementById('f-pan_dob').value === '13/08/1986'")
            await page.wait_for_selector("#pan-ok", state="hidden")  # The old approval is gone.
            assert not await page.is_disabled("#f-pan_dob")
            await driver.action("validate_pan", demo=False)
            await page.wait_for_function("!document.getElementById('pan-ok').hidden", timeout=10000)
            for _ in range(50):
                if len(answers()) == 2:
                    break
                await asyncio.sleep(0.05)
            await driver.close()
            await browser.close()
        return answers()

    assert asyncio.run(run()) == [True, True]


def test_real_chromium_reset_discards_queued_fills_and_clears_the_form(live_server, monkeypatch):
    """Pending fills must not land after a Reset, and the page's inputs must be empty afterwards."""
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        async def send(_event):
            return None

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send)
            page = driver.page
            driver.enqueue({"type": "portal_fill", "name": "aadhaar", "value": "234567890124"})
            driver.enqueue({"type": "portal_fill", "name": "name", "value": "Sunita Devi Rameshwar Enterprise"})
            driver.enqueue({"type": "portal_fill", "name": "business_name", "value": "Sunita Catering"})
            driver.enqueue({"type": "portal_fill", "name": "mobile", "value": "9876543210"})
            await asyncio.sleep(0.15)  # Let the first fill start typing while the rest sit in the queue.
            driver.enqueue({"type": "portal_reset"})
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(driver.jobs.join(), timeout=0.6)
            await page.evaluate("() => new Promise(r => setTimeout(r, 20))")
            after_reset = {
                field: await page.input_value(f"#f-{field}")
                for field in ("aadhaar", "name", "business_name", "mobile")
            }
            driver.enqueue({"type": "portal_fill", "name": "name", "value": "Asha"})
            await asyncio.wait_for(driver.jobs.join(), timeout=5.0)
            after_new = await page.input_value("#f-name")
            await driver.close()
            await browser.close()
        return after_reset, after_new

    after_reset, after_new = asyncio.run(run())
    assert after_reset == {"aadhaar": "", "name": "", "business_name": "", "mobile": ""}
    assert after_new == "Asha"


def test_real_chromium_closed_page_notifies_and_reopen_refills_without_otp(live_server, ws_client, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    # Verify a real Chromium binary can launch before running the WebSocket flow.
    async def check_chromium():
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            await browser.close()

    asyncio.run(check_chromium())

    real_open = main.open_driver
    drivers = []

    async def capture_open(*args, **kwargs):
        driver = await real_open(*args, **kwargs)
        if driver is not None:
            drivers.append(driver)
        return driver

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_BASE_URL", live_server)
    monkeypatch.setattr(main, "open_driver", capture_open)

    agent, _ = make_agent(
        calls(function_call("fill_portal", names=["aadhaar"])), say("Enter your name."),
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])), say("Please check your name."),
        calls(function_call("confirm_fields", names=["name"]),
              function_call("portal_action", action="generate_otp")), say("Enter the OTP."),
        say("OTP verified."),
        say("Checking."),
    )
    import json

    def recv_json(sock):
        while True:
            msg = sock.receive()
            if "text" in msg:
                return json.loads(msg["text"])

    def turn(sock, message_type, **message):
        sock.send_json({"type": message_type, **message})
        events = []
        while True:
            reply = recv_json(sock)
            events.append(reply)
            if reply == {"type": "thinking", "on": False}:
                return events

    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        recv_json(socket)  # hello
        assert recv_json(socket)["mode"] == "browser"
        turn(socket, "secure_value", kind="aadhaar", value="234567890124")
        cards = turn(socket, "user_text", text="Sunita Devi")
        card_id = next(e["id"] for e in cards if e["type"] == "readback")
        turn(socket, "user_text", text="haan sahi hai", card=card_id)

        async def verify_first_page():
            page = drivers[0].page
            await page.wait_for_selector("#otp-box:not([hidden])", timeout=10000)
            await drivers[0].owner_input({"kind": "otp", "box": "aadhaar", "value": "482913"})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])", timeout=10000)
            return await page.input_value("#f-name")

        assert client.portal.call(verify_first_page) == "Sunita Devi"
        turn(socket, "portal_event", event="otp_verified")

        # Close the real Chromium page directly and assert the closed notice arrives.
        client.portal.call(drivers[0].page.close)
        client.portal.call(asyncio.sleep, 0.05)
        after_close = turn(socket, "user_text", text="check")
        assert {"type": "portal_closed"} in after_close

        # Reopen and verify the new page DOM has the confirmed values back and OTP is NOT verified.
        socket.send_json({"type": "portal_reopen"})
        while True:
            ev = recv_json(socket)
            if ev.get("type") == "portal_mode":
                assert ev == {"type": "portal_mode", "mode": "browser"}
                break

        async def inspect_reopened_page():
            page = drivers[1].page
            await page.wait_for_function(
                "() => document.getElementById('f-name').value === 'Sunita Devi' "
                "&& document.getElementById('f-aadhaar').value === 'XXXX XXXX 0124'",
                timeout=10000,
            )
            return await page.input_value("#f-name"), await page.input_value("#f-aadhaar"), await page.is_hidden("#aadhaar-ok")

        name_val, aadhaar_val, otp_hidden = client.portal.call(inspect_reopened_page)
        assert name_val == "Sunita Devi"
        assert aadhaar_val == "XXXX XXXX 0124"
        assert otp_hidden is True
