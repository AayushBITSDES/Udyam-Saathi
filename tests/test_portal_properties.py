"""Property tests for owner-only Submit (P9), cleanup/slots/mic (P10), newest value wins (P5), and tap frames (P15)."""

import asyncio
import base64
import os
import time
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, example, given, settings, strategies as st

from app import main
from app.browser_portal import OWNER_ONLY, BrowserHost, PortalDriver, open_driver
from app.official_portal import OfficialDriver
from app.session import Session
from app.speech import Listener
from tests.conftest import calls, function_call, make_agent, say, send_turn
from tests.test_browser_portal import FakeCdp, FakeDriver, FakePage, driver_for
from tests.test_official_portal import StillPage


class _StuckContext:
    def __init__(self, hang):
        self.hang, self.closed = hang, False

    async def route(self, *_args):
        return None

    async def new_page(self):
        return self

    async def add_init_script(self, *_args):
        return None

    async def expose_binding(self, *_args):
        return None

    async def goto(self, *_args, **_kwargs):
        if self.hang:
            await asyncio.sleep(3600)
        raise TimeoutError("navigation timed out")

    async def close(self):
        self.closed = True


class _StuckBrowser:
    def __init__(self, hang):
        self.contexts, self.hang = [], hang

    async def new_context(self, **_kwargs):
        self.contexts.append(_StuckContext(self.hang))
        return self.contexts[-1]


class _LocatePage(StillPage):
    def __init__(self):
        self.calls = 0

    async def evaluate(self, script, arg=None):
        self.calls += 1
        return {}

    async def goto(self, *_args, **_kwargs):
        return None


# ------------------------------------------------------------------------------------------------------------
# P9. Only the owner presses Submit, Final Submit, OK, or declarations; Demo never runs on the official site.


@settings(max_examples=60, deadline=None)
@given(
    actions=st.lists(
        st.one_of(
            st.tuples(st.just("action"), st.sampled_from(["generate_otp", "validate_pan", "add_plant", "show_portal", "submit", "final_submit"]), st.booleans()),
            st.tuples(st.just("fill"), st.sampled_from(["name", "mobile", "btn-submit", "confirm-ok"])),
            st.tuples(st.just("click"), st.sampled_from([*OWNER_ONLY, "#btn-validate-pan", "#decl", "button"])),
        ),
        min_size=2,
        max_size=10,
    )
)
def test_drivers_never_click_owner_only_buttons(actions):
    async def go():
        sent = []

        async def send(event):
            sent.append(event)

        practice = driver_for(FakePage(), sent)
        official = OfficialDriver(StillPage(), FakeCdp(), send)
        for task in (official.watcher, official.worker, official.typist):
            task.cancel()

        for step in actions:
            kind = step[0]
            if kind == "action":
                _, name, demo = step
                await practice.apply({"type": "portal_action", "action": name, "demo": demo})
                await official.apply({"type": "portal_action", "action": name, "demo": demo})
            elif kind == "fill":
                _, field = step
                await practice.apply({"type": "portal_fill", "name": field, "value": "x"})
            elif kind == "click":
                _, selector = step
                with pytest.raises(PermissionError):
                    await practice.click(selector)
                with pytest.raises(PermissionError):
                    await official.click(selector)

        clicks = [entry[1] for entry in practice.page.log if entry[0] == "click"]
        assert not (set(clicks) & OWNER_ONLY)
        assert all(c == "#btn-generate-otp" for c in clicks)
        posts = [entry[1] for entry in practice.page.log if entry[0] == "post"]
        assert all(post["type"] in ("fill", "action", "reset") for post in posts)
        assert {post.get("action") for post in posts if post["type"] == "action"} <= {"generate_otp", "validate_pan", "add_plant"}
        await practice.close()

    asyncio.run(go())


@settings(max_examples=60, deadline=None)
@example([
    {"number": "UDYAM-MH-21-0012345", "receipt": True},  # Before PAN: seen, so never this submission's.
    {"otp_sent": True},
    {"otp_verified": True},
    {"pan_validated": True},
    {"pan_validated": True, "number": "UDYAM-DL-01-9999999"},  # A verification page, say: not the receipt.
    {"pan_validated": True, "number": "UDYAM-MH-21-0012345", "receipt": True},
    {"pan_validated": True, "number": "UDYAM-KA-03-0000001", "receipt": True},
])
@given(
    snapshots=st.lists(
        st.fixed_dictionaries({
            "otp_sent": st.booleans(),
            "otp_verified": st.booleans(),
            "pan_validated": st.booleans(),
            "number": st.sampled_from(["", "UDYAM-MH-21-0012345", "UDYAM-DL-01-9999999", "UDYAM-KA-03-0000001"]),
            "receipt": st.booleans(),  # The page is the load the owner's own Submit led to.
        }),
        min_size=1,
        max_size=6,
    )
)
def test_official_submitted_fires_only_on_receipt_after_step3(snapshots):
    async def go():
        sent = []

        async def send(event):
            sent.append(event)

        driver = OfficialDriver(StillPage(), None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged = True  # An unacknowledged page relays nothing: see test_official_portal.py.

        step = 1
        expected = []  # Each new number a receipt shows, once: shown to check, so a later one still gets through.
        seen = set()  # Numbers any page showed before: never this submission's.
        for snap in snapshots:
            if snap.get("receipt"):  # The page the owner's own Submit led to, just now.
                driver.submit_started = driver.submit_pressed = driver.answered = time.monotonic()
                driver.receipt_load = driver.navigations
            else:
                driver.receipt_load = None
            await driver.advance(snap)
            if snap.get("otp_verified"):
                step = max(step, 2)
            if snap.get("pan_validated"):
                step = 3
            number = snap.get("number")
            if step == 3 and number and snap.get("receipt") and number not in seen:
                expected.append(number)
            if number:
                seen.add(number)
            submitted = [e["data"] for e in sent if e.get("type") == "portal_relay" and e["data"]["type"] == "submitted"]
            assert submitted == [{"type": "submitted", "official": True, "urn": urn} for urn in expected]

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P10. Nothing is left running after a cancel, failure, cap overflow, or concurrent mic start.


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example(2, ["open_ok", "open_ok", "open_ok", "close_one", "open_ok"])
@example(4, ["open_cancel", "open_cancel", "open_cancel"])
@given(
    cap=st.sampled_from([1, 2, 4]),
    ops=st.lists(st.sampled_from(["open_ok", "open_fail", "open_cancel", "close_one"]), min_size=1, max_size=10),
)
def test_browser_host_always_frees_slots_and_respects_cap(monkeypatch, cap, ops):
    class Host(BrowserHost):
        async def get(self):
            return object()

    class SlowHost(BrowserHost):
        async def get(self):
            await asyncio.sleep(60)

    async def fake_open(browser, base, send, send_bytes=None):
        return PortalDriver(FakePage(), FakeCdp(), send)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_MAX_SESSIONS", str(cap))
    monkeypatch.setattr(PortalDriver, "open", staticmethod(fake_open))

    async def go():
        host = Host()
        slow = SlowHost()
        opened = []
        for op in ops:
            if op == "open_ok":
                before = len(opened)
                driver = await open_driver(host, "http://x", None)
                if before >= cap:
                    assert driver is None
                else:
                    assert driver is not None
                    opened.append(driver)
                assert host.active == len(opened) <= cap
            elif op == "open_fail":
                failing = Host()
                failing.get = lambda: asyncio.sleep(0, result=None)
                assert await open_driver(failing, "http://x", None) is None
                assert failing.active == 0
            elif op == "open_cancel":
                task = asyncio.create_task(open_driver(slow, "http://x", None))
                await asyncio.sleep(0)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert slow.active == 0
            elif op == "close_one" and opened:
                await opened.pop(0).close()
                assert host.active == len(opened)
        for driver in opened:
            await driver.close()
        assert host.active == 0

    asyncio.run(go())


@settings(max_examples=30, deadline=None)
@given(
    driver_cls=st.sampled_from([PortalDriver, OfficialDriver]),
    hang=st.booleans(),
    count=st.integers(1, 4),
)
def test_failed_or_timed_out_page_open_always_closes_its_context(driver_cls, hang, count):
    async def send(_event):
        return None

    async def go():
        browser = _StuckBrowser(hang)
        for _ in range(count):
            with pytest.raises((TimeoutError, asyncio.TimeoutError)):
                await asyncio.wait_for(driver_cls.open(browser, "http://127.0.0.1:1", send), 0.1)
        return browser.contexts

    contexts = asyncio.run(go())
    assert len(contexts) == count and all(context.closed for context in contexts)


@settings(max_examples=60, deadline=None)
@example([(2, False), (3, True), (4, False)])
@given(
    bursts=st.lists(
        st.tuples(st.integers(1, 4), st.booleans()),
        min_size=1,
        max_size=8,
    )
)
def test_concurrent_mic_starts_never_open_two_streams(bursts):
    class FakeStream:
        def __init__(self):
            self.closed = False
            self.sent = []

        async def send(self, event):
            self.sent.append(event)

        async def events(self):
            await asyncio.sleep(60)
            if False:
                yield {}

        async def close(self):
            self.closed = True

    async def go():
        opened = []

        async def connect(params, *, fail=False):
            await asyncio.sleep(0.01)
            if fail:
                raise RuntimeError("unavailable")
            stream = FakeStream()
            opened.append(stream)
            return stream

        sent = []

        async def send(event):
            sent.append(event)

        async def submit(_msg):
            pass

        for parallel, should_fail in bursts:
            sarvam = SimpleNamespace(realtime=lambda p, fail=should_fail: connect(p, fail=fail))
            listener = Listener(Session(), send, submit, sarvam)
            await asyncio.gather(*(listener.start() for _ in range(parallel)))
            live_open = [s for s in opened if not s.closed]
            reader = listener.reader
            if should_fail:
                assert not listener.on and not live_open and reader is None
            else:
                assert listener.on and len(live_open) == 1 and reader is not None
            await listener.stop()
            await asyncio.sleep(0)
            assert not listener.on and listener.reader is None and all(s.closed for s in opened)
            if reader is not None:
                assert reader.cancelled()

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P5. The newest value always wins on the form.


@settings(max_examples=80, deadline=None)
@example([("hold", "mobile", "9000000001"), ("enqueue", "mobile", "9000000002"), ("advance", {"otp_verified": True, "pan_validated": True})])
@given(
    ops=st.lists(
        st.one_of(
            st.tuples(st.just("hold"), st.sampled_from(["mobile", "pan"]), st.sampled_from(["9000000001", "ABCDE1234F"])),
            st.tuples(st.just("enqueue"), st.sampled_from(["mobile", "pan"]), st.sampled_from(["9000000002", "9000000003", "PQRSX9999Z"])),
            st.tuples(st.just("advance"), st.just({"otp_verified": True, "pan_validated": True})),
            st.tuples(st.just("reset")),
        ),
        min_size=2,
        max_size=10,
    )
)
def test_official_driver_newest_value_never_overwritten_by_held_or_stale_fill(ops):
    async def send(_event):
        return None

    async def go():
        page = _LocatePage()
        driver = OfficialDriver(page, None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged = True

        for op in ops:
            kind = op[0]
            if kind == "hold":
                _, name, val = op
                driver.hold(name, val, None)
            elif kind == "enqueue":
                _, name, val = op
                driver.enqueue({"type": "portal_fill", "name": name, "value": val})
            elif kind == "advance":
                await driver.advance(op[1])
            elif kind == "reset":
                await driver.apply({"type": "portal_reset"})

            while not driver.jobs.empty():
                job = driver.jobs.get_nowait()
                if job.get("type") == "portal_fill":
                    name, val = job["name"], job["value"]
                    before = page.calls
                    await driver.fill(name, val)
                    if driver.latest.get(name, val) != val:
                        assert page.calls == before  # Stale fill never touched the page.

    asyncio.run(go())


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example(2, 1)
@given(pre_turns=st.integers(1, 3), post_turns=st.integers(0, 2))
def test_reset_before_chromium_is_ready_drops_old_fills_and_keeps_post_reset_fills(ws_client, monkeypatch, pre_turns, post_turns):
    fake, ready = FakeDriver(), asyncio.Event()

    async def opened(host, base, send, send_bytes, kind=None):
        await ready.wait()
        return fake

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    pre_replies = [calls(function_call("save_field", name="gender", value="Female")), say("ठीक है।")] * pre_turns
    post_vals = ("Maharashtra", "Gujarat")[:post_turns]
    post_replies = [item for val in post_vals for item in (calls(function_call("save_field", name="state", value=val)), say("Done."))]
    agent, _ = make_agent(*pre_replies, *post_replies, say("Hi"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        for _ in range(pre_turns):
            send_turn(socket, "user_text", text="mahila")
        socket.send_json({"type": "reset"})
        for val in post_vals:
            send_turn(socket, "user_text", text=val)
        send_turn(socket, "user_text", text="Hello")
        client.portal.call(ready.set)
        assert socket.receive_json() == {"type": "portal_mode", "mode": "browser"}
    fills = [job for job in fake.jobs if isinstance(job, dict) and job["type"] == "portal_fill"]
    assert all(f["name"] != "gender" for f in fills)
    assert [f["value"] for f in fills if f["name"] == "state"] == list(post_vals)


def test_real_chromium_newest_value_wins_across_corrections_and_reset(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, lambda _e: asyncio.sleep(0))
            await driver.fill("aadhaar", "234567890124")
            await driver.fill("aadhaar", "987654321098")
            await driver.fill("name", "Old Name")
            await driver.fill("name", "New Name")
            # A correction goes through the page's own queued fill, so wait for it to land.
            await driver.page.wait_for_function(
                "() => document.getElementById('f-aadhaar').value === 'XXXX XXXX 1098'"
                " && document.getElementById('f-name').value === 'New Name'", timeout=5000)
            await driver.apply({"type": "portal_reset"})
            await driver.page.wait_for_function("() => document.getElementById('f-name').value === ''")
            await driver.fill("name", "Fresh Owner")
            assert await driver.page.input_value("#f-name") == "Fresh Owner"
            await driver.close()
            await browser.close()

    asyncio.run(run())


# ------------------------------------------------------------------------------------------------------------
# P15. Every owner tap shows up on the phone.


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    steps=st.lists(
        st.one_of(
            st.tuples(st.just("click")),
            st.tuples(st.just("ack")),
            st.tuples(st.just("view"), st.booleans()),
        ),
        min_size=2,
        max_size=10,
    )
)
def test_owner_tap_always_captures_a_fresh_frame_when_viewing(monkeypatch, steps):
    async def go():
        frames, now = [], [10.0]
        driver = driver_for(FakePage(), frames=frames)
        driver.size = (400, 800)
        driver.pump.clock = lambda: now[0]
        send = driver.cdp.send
        shots = [0]

        async def capture(method, params=None):
            await send(method, params)
            if method == "Page.captureScreenshot":
                shots[0] += 1
                return {"data": base64.b64encode(f"shot-{shots[0]}".encode()).decode()}

        monkeypatch.setattr(driver.cdp, "send", capture)
        await driver.start_screencast()
        for step in steps:
            now[0] += 0.2
            kind = step[0]
            if kind == "ack":
                await driver.owner_input({"kind": "ack"})
            elif kind == "view":
                await driver.set_viewing(step[1])
            elif kind == "click":
                before_shots, before_frames = shots[0], len(frames)
                was_waiting = driver.pump.waiting
                await driver.owner_input({"kind": "click", "x": 100, "y": 200})
                if driver.casting:
                    assert shots[0] == before_shots + 1
                    if not was_waiting:
                        assert len(frames) == before_frames + 1
                else:
                    assert shots[0] == before_shots
        await driver.close()

    asyncio.run(go())


def test_real_chromium_owner_tap_sends_a_fresh_frame_for_dialog(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        frames = []

        async def send_bytes(frame):
            frames.append(frame)

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, lambda _e: asyncio.sleep(0), send_bytes=send_bytes)
            await driver.start_screencast()
            await driver.owner_input({"kind": "ack"})
            before = len(frames)
            box = await driver.page.locator("#f-name").bounding_box()
            await asyncio.sleep(0.15)
            await driver.owner_input({"kind": "click", "x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2})
            await driver.close()
            await browser.close()
        return frames, before

    frames, before = asyncio.run(run())
    assert len(frames) > before
    assert all(frame[12:14] == b"\xff\xd8" for frame in frames)
