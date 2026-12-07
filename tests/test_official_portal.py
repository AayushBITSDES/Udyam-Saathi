"""PORTAL_TARGET=official: the real Udyam form in the browser portal. Fields found by official ID or label,
postbacks waited out, held until their step, every button left to the owner, and the steps relayed. The
real-Chromium test runs against tests/fixtures/official.html, a stand-in with the official IDs and markup;
it is skipped unless Python Playwright and a Chromium are installed (not in CI)."""

import asyncio
import functools
import os
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.browser_portal import PortalDriver
from app.fields import FIELDS
from app.official_portal import CONTROLS, ON_SCREEN, OfficialDriver, official_url, origin, portal_target, typed
from app.session import Fact, Session
from app.tools import ToolRunner

FIXTURES = Path(__file__).parent / "fixtures"


def test_every_field_has_an_official_place_or_is_left_to_the_owner():
    assert set(FIELDS) == set(CONTROLS) | ON_SCREEN


def test_values_are_typed_the_way_the_official_boxes_accept_them():
    assert typed("aadhaar", "2345 6789 0124") == "234567890124"
    assert typed("investment", "5,00,000") == "500000"
    assert typed("pan", "abcde 1234f") == "ABCDE1234F"
    assert typed("business_name", "  Sunita Catering ") == "Sunita Catering"


def test_the_target_is_practice_unless_official_is_asked_for(monkeypatch):
    monkeypatch.delenv("PORTAL_TARGET", raising=False)
    assert portal_target() == "practice"
    monkeypatch.setenv("PORTAL_TARGET", " Official ")
    assert portal_target() == "official"


def test_on_the_official_site_the_model_asks_the_owner_to_press_each_button():
    sent = []

    async def send(event):
        sent.append(event)

    async def go():
        session = Session(official=True)
        runner = ToolRunner(session, send)
        session.filled.update({"aadhaar", "name"})
        otp = await runner.portal_action("generate_otp")
        session.vault["pan"] = "ABCDE1234F"
        for name in ("organisation_type", "pan_name", "pan_dob"):
            session.facts[name] = Fact("x", "confirmed")
        session.filled.update({"organisation_type", "pan", "pan_name", "pan_dob"})
        pan = await runner.portal_action("validate_pan")
        return otp, pan

    otp, pan = asyncio.run(go())
    assert "presses Validate & Generate OTP" in otp
    assert "press PAN Validate" in pan
    assert [event.get("action", event.get("tab")) for event in sent] == ["generate_otp", "portal", "validate_pan"]


def test_an_ambiguous_official_verification_asks_for_a_new_conversation():
    from app.agent import Agent
    from app.main import handle

    sent = []

    async def send(event):
        sent.append(event)

    session = Session(official=True)
    session.store_vault("aadhaar", "234567890124")
    session.mark_filled("name", "Sunita Devi")
    asyncio.run(handle(session, send, Agent(None), None,
                       {"type": "portal_event", "event": "otp_verified", "revision": {}}))
    assert not session.otp_verified
    errors = [e["message"] for e in sent if e["type"] == "error"]
    assert len(errors) == 1 and "New conversation" in errors[0]
    assert {e["type"] for e in sent} == {"thinking", "error"}  # No model turn.


def test_the_model_hears_which_fields_the_owner_fills_on_screen():
    session = Session(official=True, on_screen={"nic_code", "email"})
    state = session.turn_state()
    assert "official Udyam registration site" in state
    assert "no box for email, nic_code" in state
    assert "official" not in Session().turn_state()


class StillPage:
    """A page that never changes: enough for the driver's bookkeeping."""

    @property
    def url(self):
        return official_url()

    async def evaluate(self, script, arg=None):
        return None


def test_steps_relay_once_in_order_and_release_held_fills():
    sent = []

    async def send(event):
        sent.append(event)

    async def go():
        driver = OfficialDriver(StillPage(), None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged = True
        driver.held = {"pan": "ABCDE1234F", "mobile": "9876543210"}
        await driver.advance({"number": "UDYAM-MH-21-0012345"})  # Already registered: not this submission.
        await driver.advance({"otp_sent": True})
        await driver.advance({"otp_sent": True, "otp_verified": True})
        released = [driver.jobs.get_nowait()["name"] for _ in range(driver.jobs.qsize())]
        await driver.advance({"otp_verified": True, "pan_validated": True})
        released += [driver.jobs.get_nowait()["name"] for _ in range(driver.jobs.qsize())]
        await driver.advance({"pan_validated": True, "number": "UDYAM-MH-21-0012345"})
        with pytest.raises(PermissionError):
            await driver.click("#ctl00_ContentPlaceHolder1_btnsubmit")
        return released

    released = asyncio.run(go())
    assert released == ["pan", "mobile"]
    relayed = [event["data"] for event in sent]
    assert [data["type"] for data in relayed] == ["otp_sent", "otp_verified", "pan_validated", "submitted"]
    assert relayed[-1] == {"type": "submitted", "official": True, "urn": "UDYAM-MH-21-0012345"}


class CountingPage(StillPage):
    def __init__(self):
        self.calls = 0

    async def evaluate(self, script, arg=None):
        self.calls += 1


def test_a_held_or_queued_old_value_never_overwrites_a_correction():
    async def send(_event):
        return None

    async def go():
        page = CountingPage()
        driver = OfficialDriver(page, None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged = True
        driver.held = {"mobile": "9000000001"}  # Held before the form showed the mobile box.
        driver.enqueue({"type": "portal_fill", "name": "mobile", "value": "9000000002"})  # The correction.
        await driver.advance({"otp_verified": True, "pan_validated": True})  # Releases the held old number.
        jobs = [driver.jobs.get_nowait() for _ in range(driver.jobs.qsize())]
        assert [job["value"] for job in jobs] == ["9000000002", "9000000001"]
        await driver.fill("mobile", "9000000001")
        return page.calls

    assert asyncio.run(go()) == 0  # The stale job touched nothing.


def test_demo_is_refused_while_the_official_site_is_configured(ws_client, monkeypatch):
    from app import main

    async def never_ready(host, base, send, send_bytes, kind=None):
        await asyncio.sleep(3600)  # Chromium still starting.

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setattr(main, "open_driver", never_ready)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["config"]["official"] is True
        socket.send_json({"type": "demo"})
        error = socket.receive_json()
    assert error["type"] == "error" and "Demo" in error["message"]


@pytest.mark.parametrize("target", ["official", "practice"])
def test_input_waits_for_the_displayed_destination(ws_client, monkeypatch, target):
    from app import main
    from tests.conftest import send_turn

    release = threading.Event()

    class ReadyDriver(OfficialDriver):
        def __init__(self):
            from types import SimpleNamespace
            self.page = SimpleNamespace(url="https://registration.example:8443/fixture?test=1")

        async def start_screencast(self):
            pass

        async def close(self):
            pass

    async def delayed_open(*args):
        while not release.is_set():
            await asyncio.sleep(0.01)
        return ReadyDriver() if target == "official" else None

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setenv("PORTAL_OFFICIAL_URL", "https://registration.example:8443/fixture")
    monkeypatch.setattr(main, "open_driver", delayed_open)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        socket.send_json({"type": "portal_ready", "target": target})
        socket.send_json({"type": "secure_value", "kind": "aadhaar", "value": "234567890124", "id": "early"})
        assert socket.receive_json()["id"] == "early"
        release.set()
        mode = socket.receive_json()
        assert mode["type"] == "portal_mode" and mode.get("target", "practice") == target
        socket.send_json({"type": "portal_ready", "target": "practice" if target == "official" else "official"})
        socket.send_json({"type": "user_text", "text": "hello"})
        assert socket.receive_json()["type"] == "error"
        hostname = "registration.example" if target == "official" else None
        assert mode.get("hostname") == hostname
        socket.send_json({"type": "portal_ready", "target": target, "hostname": "wrong.example"})
        socket.send_json({"type": "user_text", "text": "hello"})
        assert socket.receive_json()["type"] == "error"
        socket.send_json({"type": "portal_ready", "target": target, "hostname": hostname})
        events = send_turn(socket, "user_text", text="hello")
        assert any(e["type"] == "transcript" and e["text"] == "hello" for e in events)
        assert not any(e["type"] == "portal_fill" for e in events)


@pytest.mark.parametrize("start, away", [
    ("https://udyamregistration.gov.in/UdyamRegistration.aspx", "https://elsewhere.example/form"),
    ("https://udyamregistration.gov.in/UdyamRegistration.aspx", "http://udyamregistration.gov.in/UdyamRegistration.aspx"),
    ("https://udyamregistration.gov.in:8443/UdyamRegistration.aspx", None),  # Loaded off the origin.
])
def test_input_is_locked_off_the_configured_origin_until_the_form_is_acknowledged(ws_client, monkeypatch, start, away):
    from types import SimpleNamespace

    from app import main
    from tests.conftest import send_turn

    official = "https://udyamregistration.gov.in/UdyamRegistration.aspx"
    moves = [away, official] if away else [official]
    steps = [threading.Event() for _ in moves]
    drivers = []

    class MovingDriver(OfficialDriver):
        def __init__(self):
            self.page = SimpleNamespace(url=start, main_frame=SimpleNamespace(url=start))
            self.acknowledged, self.at, self.held = False, origin(start), {}
            drivers.append(self)

        async def start_screencast(self):
            async def later():  # A redirect, say, then the way back.
                for step, url in zip(steps, moves):
                    while not step.is_set():
                        await asyncio.sleep(0.01)
                    self.page.url = self.page.main_frame.url = url
                    self.on_navigated(self.page.main_frame)
            self.mover = asyncio.ensure_future(later())

        async def close(self):
            pass

    async def opened(*args):
        return MovingDriver()

    def locked():
        for host in ("udyamregistration.gov.in", "elsewhere.example", None):  # Nothing unlocks it here.
            socket.send_json({"type": "portal_ready", "target": "official", "hostname": host})
            socket.send_json({"type": "user_text", "text": "hello"})
            assert socket.receive_json()["type"] == "error"
        assert not drivers[0].acknowledged and not drivers[0].on_acknowledged_host()

    monkeypatch.delenv("PORTAL_OFFICIAL_URL", raising=False)
    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setattr(main, "open_driver", opened)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        if away:
            assert socket.receive_json()["hostname"] == "udyamregistration.gov.in"
            socket.send_json({"type": "portal_ready", "target": "official", "hostname": "udyamregistration.gov.in"})
            steps[0].set()
        mode = socket.receive_json()
        assert mode["type"] == "portal_mode" and mode["hostname"] is None
        locked()
        steps[-1].set()
        assert socket.receive_json()["hostname"] == "udyamregistration.gov.in"
        assert not drivers[0].acknowledged  # Back on the form, but not acknowledged yet.
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": "udyamregistration.gov.in"})
        events = send_turn(socket, "user_text", text="hello")
        assert any(e["type"] == "transcript" and e["text"] == "hello" for e in events)
        assert drivers[0].on_acknowledged_host()


class StuckContext:
    """A browser context whose page never loads: it times out, or hangs until the session gives up."""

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


class StuckBrowser:
    def __init__(self, hang):
        self.contexts = []
        self.hang = hang

    async def new_context(self, **_kwargs):
        self.contexts.append(StuckContext(self.hang))
        return self.contexts[-1]


@pytest.mark.parametrize("driver", [PortalDriver, OfficialDriver])
@pytest.mark.parametrize("hang", [False, True])
def test_a_page_that_fails_to_open_closes_its_context(driver, hang):
    async def send(_event):
        return None

    async def go():
        browser = StuckBrowser(hang)
        for _ in range(3):
            with pytest.raises((TimeoutError, asyncio.TimeoutError)):
                await asyncio.wait_for(driver.open(browser, "http://127.0.0.1:1", send), 0.2)
        return browser.contexts

    contexts = asyncio.run(go())
    assert len(contexts) == 3 and all(context.closed for context in contexts)


# ------------------------------------------------------------------------------------------------------------
# Against a real Chromium and the stand-in form.

class FixtureHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        return None

    def do_GET(self):  # noqa: N802 (http.server's name)
        if self.path == "/elsewhere":  # A redirect to another host, which route checks never see.
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/official.html")
            self.end_headers()
            return
        path = FIXTURES / self.path.lstrip("/").split("?")[0]
        if not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes().replace(b"__PORT__", str(self.server.server_port).encode())
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if path.suffix == ".html" else "text/javascript")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def official_form(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(FixtureHandler, directory=str(FIXTURES)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("PORTAL_OFFICIAL_URL", f"http://127.0.0.1:{server.server_port}/official.html")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("HTTP_PROXY", raising=False)
    yield
    server.shutdown()


async def tap(driver, selector, wait=True):
    """The owner's tap on the picture, at the control's centre."""
    page = driver.page
    await page.locator(selector).scroll_into_view_if_needed()
    box = await page.locator(selector).bounding_box()
    await driver.owner_input({"kind": "click", "x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2})
    if wait:
        await driver.inputs.join()


async def until(check, timeout=5.0):
    for _ in range(int(timeout / 0.1)):
        result = check()
        if asyncio.iscoroutine(result):
            result = await result
        if result:
            return
        await asyncio.sleep(0.1)
    raise AssertionError("timed out")


def test_real_chromium_fills_the_official_form_and_leaves_every_button_to_the_owner(official_form):
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        sent, report = [], []

        async def send(event):
            sent.append(event)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)

            async def fill(name, value, revision=None):  # Through the driver's queue, the way the server sends fills.
                driver.enqueue({"type": "portal_fill", "name": name, "value": value, "revision": revision})
                await driver.jobs.join()

            driver.report = lambda name, ok: report.append((name, ok))
            driver.acknowledged = True
            page = driver.page
            value = page.input_value
            assert await page.evaluate("window.tracked === undefined")  # Other hosts are blocked.

            await fill("aadhaar", "2345 6789 0124", "number-v1")
            await fill("name", "Sunita Devi", "name-v1")
            await fill("organisation_type", "Proprietary")  # Not shown yet: held, not reported.
            assert await value(P + "txtadharno") == "234567890124"
            assert await value(P + "txtownername") == "Sunita Devi"
            assert report == [("aadhaar", True), ("name", True)]

            driver.enqueue({"type": "portal_action", "action": "generate_otp"})
            await driver.jobs.join()  # Brought into view, never pressed.
            await asyncio.sleep(0.3)
            assert await page.is_hidden(P + "otpBlock")
            await tap(driver, P + "chkDecarationA")
            await tap(driver, P + "btnValidateAadhaar")
            await until(lambda: "otp_sent" in relayed())
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "value": "123456"})
            assert await page.locator(P + "txtOtp1").input_value() == ""
            await fill("aadhaar", "345678901235", "number-v2")  # The old challenge is already outstanding.
            await tap(driver, P + "txtOtp1")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await driver.inputs.join()
            await tap(driver, P + "btnValidate")
            await until(lambda: "otp_verified" in relayed())
            result = next(e["data"] for e in sent if e.get("data", {}).get("type") == "otp_verified")
            assert result["revision"] == {"aadhaar": "number-v1", "name": "name-v1"}
            await fill("aadhaar", "456789012346")
            assert await value(P + "txtadharno") == "345678901235"
            # The held type of organisation goes in by itself, and its postback redraws the PAN block.
            await until(lambda: _is(value(P + "ddlTypeofOrg"), "1"))
            await fill("pan", "abcde1234f")
            await fill("pan_name", "SUNITA DEVI")  # No known ID: found by its label.
            await fill("pan_dob", "12/08/1986")  # A read-only calendar box.
            assert await value(P + "txtPan") == "ABCDE1234F"
            assert await value(P + "txtPanName") == "SUNITA DEVI"
            assert await value(P + "txtdob") == "12/08/1986"
            await fill("business_name", "Sunita Catering")  # After PAN: held.

            await tap(driver, P + "chkDecarationP")
            await tap(driver, P + "btnValidatePan")
            await until(lambda: "pan_validated" in relayed())
            await until(lambda: _is(value(P + "txtEnterprisename"), "Sunita Catering"))
            await fill("gstin", "Exempted")
            await fill("social_category", "OBC")
            await fill("investment", "5,00,000")
            await fill("email", "s@example.com")  # No such box here: the owner fills it.
            await fill("nic_code", "56210 Event catering")
            await fill("bank_account", "1234567890")  # Its label is there but its box is not; it would fit IFSC.
            assert await value(P + "txtifsc") == ""
            await fill("ifsc", "sbin0001624")
            assert await value(P + "txtifsc") == "SBIN0001624"
            assert ("bank_account", False) in report
            assert await page.is_checked(P + "rblWhetherGstn_2")
            assert await page.is_checked("#cat3")
            assert await value(P + "txtDepCost") == "500000"
            assert ("email", False) in report and ("nic_code", False) in report
            assert not any(name in ("organisation_type", "business_name") and not ok for name, ok in report)
            assert not await page.is_checked(P + "chkDecaration")  # Declarations are the owner's.

            # A number in the form's own text (an "already registered" notice, say) is not a submission.
            await page.evaluate("n => { document.getElementById(n).textContent = 'Already registered: "
                                "UDYAM-MH-21-0099999'; }", P[1:] + "lblmsg")
            await asyncio.sleep(2.5)  # The watcher reads the page every second.
            assert "submitted" not in relayed()
            with pytest.raises(PermissionError):
                await driver.click(P + "btnsubmit")
            # The site asks "are you sure?": the question goes to the owner.
            await tap(driver, P + "btnsubmit", wait=False)
            await until(lambda: "dialog" in relayed())
            dialog = next(e["data"] for e in sent if e["type"] == "portal_relay" and e["data"]["type"] == "dialog")
            assert dialog == {"type": "dialog", "kind": "confirm", "text": "Are you sure you want to submit?"}
            await driver.owner_input({"kind": "dialog", "ok": True})
            await until(lambda: "submitted" in relayed())
            await driver.close()
            await browser.close()
        return sent

    sent = asyncio.run(run())
    data = [event["data"] for event in sent if event["type"] == "portal_relay"]
    assert [d["type"] for d in data] == ["otp_sent", "otp_verified", "pan_validated", "dialog", "submitted"]
    assert data[-1]["urn"] == "UDYAM-MH-21-0012345"


async def _is(pending, expected):
    return await pending == expected


@pytest.mark.parametrize("corrected", [False, True])
def test_real_chromium_a_retry_after_a_refused_press_counts_only_for_unchanged_details(official_form, corrected):
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.acknowledged = True

            async def fill(name, value, revision):
                driver.enqueue({"type": "portal_fill", "name": name, "value": value, "revision": revision})
                await driver.jobs.join()

            await fill("aadhaar", "234567890124", "number-v1")
            await fill("name", "Sunita Devi", "name-v1")
            await tap(driver, P + "btnValidateAadhaar", wait=False)  # Declaration unticked: refused, nothing sent.
            await until(lambda: "dialog" in relayed())
            await driver.owner_input({"kind": "dialog", "ok": True})
            await driver.inputs.join()
            assert await driver.page.is_hidden(P + "otpBlock")
            await tap(driver, P + "chkDecarationA")
            if corrected:
                await fill("aadhaar", "345678901235", "number-v2")
            await tap(driver, P + "btnValidateAadhaar")
            await until(lambda: "otp_sent" in relayed())
            await tap(driver, P + "txtOtp1")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await driver.inputs.join()
            await tap(driver, P + "btnValidate")
            await until(lambda: "otp_verified" in relayed())
            await driver.close()
            await browser.close()
        return next(e["data"] for e in sent if e.get("data", {}).get("type") == "otp_verified")

    # The refused press can't be ruled out, so after a correction the success is ambiguous: the conversation
    # asks for a New conversation. The same details pressed again still verify.
    expected = {} if corrected else {"aadhaar": "number-v1", "name": "name-v1"}
    assert asyncio.run(run())["revision"] == expected


def test_real_chromium_types_nothing_on_a_host_the_owner_did_not_acknowledge(official_form):
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        moved, report = [], []

        async def send(_event):
            return None

        async def on_moved(host):
            moved.append(host)

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.report = lambda name, ok: report.append((name, ok))
            driver.moved = on_moved
            driver.acknowledged = True
            form = driver.url
            driver.url = driver.url.replace("/official.html", "/elsewhere")
            driver.enqueue({"type": "portal_reset"})
            await driver.jobs.join()
            await until(lambda: moved == [False])
            assert not driver.acknowledged

            driver.enqueue({"type": "portal_fill", "name": "aadhaar", "value": "2345 6789 0124"})
            await driver.jobs.join()
            await tap(driver, P + "txtownername")
            await driver.owner_input({"kind": "text", "text": "Sunita"})
            await driver.inputs.join()
            await asyncio.sleep(1.5)  # The watcher must not release the held fill either.
            assert await driver.page.input_value(P + "txtadharno") == ""
            assert await driver.page.input_value(P + "txtownername") == ""
            assert report == [] and driver.held == {"aadhaar": "2345 6789 0124"}

            await driver.page.goto(form)  # Back on the form: still nothing until the phone acknowledges it.
            await until(lambda: moved == [False, True])
            await asyncio.sleep(1.5)
            assert await driver.page.input_value(P + "txtadharno") == "" and driver.held
            driver.acknowledged = True
            await until(lambda: _is(driver.page.input_value(P + "txtadharno"), "234567890124"))
            await driver.close()
            await browser.close()

    asyncio.run(run())


def test_real_chromium_a_fill_held_off_the_form_keeps_its_otp_revision(official_form):
    """#47 holds fills while the page is off the form; #55 tags Aadhaar and name with their OTP revision. A held
    fill must keep its revision, or the OTP verified afterwards could never match the conversation."""
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        sent, moved = [], []

        async def send(event):
            sent.append(event)

        async def on_moved(back):
            moved.append(back)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.moved, driver.acknowledged = on_moved, True
            form = driver.url
            await driver.page.goto(form.replace("/official.html", "/elsewhere"))  # A redirect off the form.
            await until(lambda: moved == [False])
            for name, value, revision in (("aadhaar", "234567890124", "number-v1"), ("name", "Sunita Devi", "name-v1")):
                driver.enqueue({"type": "portal_fill", "name": name, "value": value, "revision": revision})
            await driver.jobs.join()
            assert set(driver.held) == {"aadhaar", "name"}

            await driver.page.goto(form)
            await until(lambda: moved == [False, True])
            driver.acknowledged = True  # The phone acknowledged the form again: the held fills go in.
            await until(lambda: _is(driver.page.input_value(P + "txtownername"), "Sunita Devi"))
            await driver.jobs.join()
            assert await driver.page.input_value(P + "txtadharno") == "234567890124"

            await tap(driver, P + "chkDecarationA")
            await tap(driver, P + "btnValidateAadhaar")
            await until(lambda: "otp_sent" in relayed())
            await tap(driver, P + "txtOtp1")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await driver.inputs.join()
            await tap(driver, P + "btnValidate")
            await until(lambda: "otp_verified" in relayed())
            await driver.close()
            await browser.close()
        return next(e["data"] for e in sent if e.get("data", {}).get("type") == "otp_verified")

    assert asyncio.run(run())["revision"] == {"aadhaar": "number-v1", "name": "name-v1"}
