"""PORTAL_TARGET=official: the real Udyam form in the browser portal. Fields found by official ID or label,
postbacks waited out, held until their step, every button left to the owner, and the steps relayed. The
real-Chromium tests are in test_official_portal_chromium.py."""

import asyncio
import threading
import time

import pytest

from app.fields import FIELDS
from app.official_portal import CONTROLS, ON_SCREEN, OfficialDriver, kept, official_url, origin, portal_target, typed
from app.session import Fact, Session
from app.tools import ToolRunner


def test_every_field_has_an_official_place_or_is_left_to_the_owner():
    assert set(FIELDS) == set(CONTROLS) | ON_SCREEN


def test_values_are_typed_the_way_the_official_boxes_accept_them():
    assert typed("aadhaar", "2345 6789 0124") == "234567890124"
    assert typed("investment", "5,00,000") == "500000"
    assert typed("pan", "abcde 1234f") == "ABCDE1234F"
    assert typed("business_name", "  Sunita Catering ") == "Sunita Catering"


def test_only_a_value_the_box_still_holds_after_settling_counts_as_kept():
    # The readback behind an official fill acknowledgement: regrouped digits and upper-cased codes are
    # the same value; a redrawn-empty, different, or cleared box never is.
    assert kept("aadhaar", "234567890124", "2345 6789 0124")
    assert kept("investment", "500000", "5,00,000")
    assert kept("pan", "ABCDE1234F", "abcde1234f")
    assert kept("business_name", "Sunita Catering", " Sunita Catering ")
    assert not kept("aadhaar", "234567890124", "")
    assert not kept("aadhaar", "234567890124", "2345 6789 0125")
    assert not kept("workers_female", "0", "")
    assert not kept("pan", "ABCDE1234F", None)
    assert not kept("business_name", "Sunita Catering", "Sunita Foods")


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
        session.filled.update({"business_name", "address_flat", "address_village", "address_city", "pin", "state", "district"})
        plant = await runner.portal_action("add_plant")
        return otp, pan, plant

    otp, pan, plant = asyncio.run(go())
    assert "presses Validate & Generate OTP" in otp
    assert "press PAN Validate" in pan
    assert "Add Unit" in plant and "Add Plant" in plant
    # The model is never told which site it is on: the button steps say "the form", not "the official site".
    for result in (otp, pan, plant):
        assert "official site" not in result.lower() and "practice" not in result.lower()
    assert [event.get("action", event.get("tab")) for event in sent][:3] == ["generate_otp", "portal", "validate_pan"]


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


def test_an_official_pan_success_counts_only_for_the_details_validation_was_asked_for():
    """The site validates once and does not say which details it checked: a success that comes after a PAN
    correction was sent cannot mark the corrected details validated in the app."""
    async def send(event):
        pass

    async def ask(session):
        session.vault["pan"] = "ABCDE1234F"
        for name in ("organisation_type", "pan_name", "pan_dob"):
            session.facts[name] = Fact("x", "confirmed")
        session.filled.update({"organisation_type", "pan", "pan_name", "pan_dob"})
        await ToolRunner(session, send).portal_action("validate_pan")

    late = Session(official=True)
    asyncio.run(ask(late))
    late.begin_fill("pan_name", "Sunita D")  # Changed and sent again before the site answered.
    assert late.validate_pan(True) is False and not late.pan_validated

    kept = Session(official=True)
    asyncio.run(ask(kept))
    assert kept.validate_pan(True) is True and kept.pan_validated

    # Asked again after the correction: still unknown which press the one answer is for.
    again = Session(official=True)
    asyncio.run(ask(again))
    again.facts["pan_name"] = Fact("Sunita D", "confirmed")
    again.begin_fill("pan_name", "Sunita D")
    again.apply_fill_ack(next(iter(again.pending_fills)), True)
    asyncio.run(ToolRunner(again, send).portal_action("validate_pan"))
    assert again.validate_pan(True) is False and not again.pan_validated

    # Nothing but a later success can record it: no tool call marks the corrected details validated.
    asyncio.run(ToolRunner(again, send).portal_action("validate_pan"))
    assert not again.pan_validated

    # A reopened page that validated once is not asked to validate again, even when which details it checked
    # is unknown.
    reopened = Session(official=True)
    asyncio.run(ask(reopened))
    reopened.reverify_pan = True
    reopened.begin_fill("pan_name", "Sunita D")
    assert reopened.validate_pan(True) is False and not reopened.reverify_pan


def test_the_model_hears_which_fields_the_owner_fills_on_screen():
    session = Session(official=True, on_screen={"nic_code", "email"})
    state = session.turn_state()
    assert "the owner ticks every declaration" in state
    assert "no box for email, nic_code" in state
    assert "ticks every declaration" not in Session().turn_state()


class StillPage:
    """A page that never changes: enough for the driver's bookkeeping."""

    @property
    def url(self):
        return official_url()

    async def evaluate(self, script, arg=None):
        return None


class ClosingPage(StillPage):
    """A page the owner can close: the driver listens for it."""

    def __init__(self):
        self.handlers = []

    def on(self, event, handler):
        self.handlers.append(handler)

    def remove_listener(self, event, handler):
        return None

    async def close(self):
        for handler in self.handlers:
            handler(self)


def test_an_unexpected_close_stops_the_watcher_and_typist():
    sent = []

    async def send(event):
        sent.append(event)

    async def go():
        page = ClosingPage()
        driver = OfficialDriver(page, None, send)
        await page.close()
        await asyncio.sleep(0.05)
        return driver.watcher.done(), driver.typist.done(), driver.worker.done()

    assert asyncio.run(go()) == (True, True, True)
    assert {"type": "portal_closed"} in sent


def test_steps_relay_once_in_order_and_release_held_fills():
    sent = []

    async def send(event):
        sent.append(event)

    async def go():
        driver = OfficialDriver(StillPage(), None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged = True
        driver.hold("pan", "ABCDE1234F", None)
        driver.hold("mobile", "9876543210", None)
        await driver.advance({"number": "UDYAM-MH-21-0099999", "on_form": True})  # Already registered: not this one.
        await driver.advance({"otp_sent": True})
        await driver.advance({"otp_sent": True, "otp_verified": True})
        released = [driver.jobs.get_nowait()["name"] for _ in range(driver.jobs.qsize())]
        await driver.advance({"otp_verified": True, "pan_validated": True})
        released += [driver.jobs.get_nowait()["name"] for _ in range(driver.jobs.qsize())]
        await driver.advance({"pan_validated": True, "number": "UDYAM-MH-21-0088888"})  # Not after Submit.
        assert len(sent) == 3
        driver.submit_started = driver.submit_pressed = driver.answered = time.monotonic()  # The owner's Submit...
        driver.receipt_load = driver.navigations  # ...and this is the page the site's answer led to.
        await driver.advance({"pan_validated": True, "number": "UDYAM-MH-21-0012345"})
        with pytest.raises(PermissionError):
            await driver.click("#ctl00_ContentPlaceHolder1_btnsubmit")
        return released

    released = asyncio.run(go())
    assert released == ["pan", "mobile"]
    relayed = [event["data"] for event in sent]
    assert [data["type"] for data in relayed] == ["otp_sent", "otp_verified", "pan_validated", "submitted"]
    assert relayed[-1] == {"type": "submitted", "official": True, "urn": "UDYAM-MH-21-0012345"}


def test_only_loads_after_the_owners_armed_submit_on_the_form_can_be_the_receipt():
    """A receipt candidate is a load off the form after the owner's Submit press, and the press stays armed
    across loads (a "processing" page, then the receipt). Another tap, a declined "are you sure?", a load off
    the site or the window running out takes it back; a press off the form or unacknowledged never arms it."""
    from types import SimpleNamespace

    from app import official_portal

    async def send(_event):
        return None

    def at(path, site=None):
        return (site or official_url().rsplit("/", 1)[0]) + path

    async def go():
        page = StillPage()
        page.main_frame = SimpleNamespace(url=at("/official.html"))  # One main frame; its URL changes per load.
        driver = OfficialDriver(page, None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.form, driver.acknowledged = "/official.html", True
        tap = {"frame": page.main_frame}  # A press is checked against the frame's URL when it is made.
        landed = []

        def go_to(path, site=None):
            page.main_frame.url = at(path, site)
            driver.on_navigated(page.main_frame)
            return driver.receipt_load == driver.navigations

        def land(path, *presses, start="/official.html"):
            """From `start`, the owner's taps (True for Submit), then the page loads `path`."""
            go_to(start)
            for submit in presses:
                driver.capture_press(tap, submit)
            landed.append(go_to(path))

        land("/verify.html")  # No press at all.
        land("/verify.html", False)  # The owner tapped a link, not Submit.
        land("/verify.html", True, False)  # Submit, then another tap before the page left.
        land("/processing.html", True)  # Submit leads to a processing page...
        landed.append(go_to("/receipt.html"))  # ...and still armed for the receipt after it.
        go_to("/official.html")
        driver.capture_press(tap, True)
        driver.dialog = SimpleNamespace(type="confirm", message="Are you sure?", dismiss=lambda: asyncio.sleep(0))
        await driver.owner_input({"kind": "dialog", "ok": False})  # "Are you sure?" declined.
        landed.append(go_to("/verify.html"))  # The site moves on by itself: not a receipt.
        land("/receipt.html", True, start="/verify.html")  # Pressed on another page, not on the form.
        driver.acknowledged = False
        land("/receipt.html", True)  # Pressed while the phone had not acknowledged the form.
        driver.acknowledged = True
        go_to("/official.html")
        driver.capture_press(tap, True)
        go_to("/elsewhere", "https://elsewhere.example")  # Off the site: disarmed.
        landed.append(go_to("/receipt.html"))
        driver.acknowledged = True  # The phone acknowledges the form again.
        go_to("/official.html")
        driver.capture_press(tap, True)
        driver.submit_started -= official_portal.RECEIPT_WINDOW + 1
        landed.append(go_to("/receipt.html"))  # Too long after the press.
        land("/official.html", True)  # Submit that redraws the form itself.
        go_to("/official.html")
        driver.capture_press(tap, True)
        await driver.on_dialog(SimpleNamespace(type="alert", message="Please fill all fields"))  # A refusal.
        driver.dialog = SimpleNamespace(type="confirm", message="Are you sure?", accept=lambda: asyncio.sleep(0))
        await driver.owner_input({"kind": "dialog", "ok": True})  # The owner presses OK on the alert.
        landed.append(go_to("/verify.html"))  # The site moves on by itself: not a receipt.
        go_to("/official.html")
        driver.capture_press(tap, True)
        driver.submit_pressed -= official_portal.RECEIPT_STEP + 1
        landed.append(go_to("/receipt.html"))  # Nothing came of the press for too long.
        go_to("/official.html")
        driver.capture_press(tap, True)
        driver.submit_pressed -= official_portal.RECEIPT_STEP + 1  # The owner took a while to answer...
        driver.dialog = SimpleNamespace(type="confirm", message="Are you sure?", accept=lambda: asyncio.sleep(0))
        await driver.owner_input({"kind": "dialog", "ok": True})  # ...then accepted "are you sure?".
        landed.append(go_to("/receipt.html"))
        return landed

    assert asyncio.run(go()) == [False, False, False, True, True, False, False, False, False, False, False,
                                 False, False, True]


def test_only_the_forms_own_postback_answers_a_submit():
    """A page load that began as a POST from the form (through redirects) is the site answering a Submit; a GET,
    a POST from elsewhere or another frame is not. The answer coming back as the form itself disarms the press."""
    from types import SimpleNamespace

    async def send(_event):
        return None

    async def go():
        page = StillPage()
        page.main_frame = SimpleNamespace(url=official_url())
        driver = OfficialDriver(page, None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged = True
        base = official_url().rsplit("/", 1)[0]

        def request(method, url, frame=page.main_frame, came_from=None):
            return SimpleNamespace(method=method, url=url, frame=frame, redirected_from=came_from,
                                   is_navigation_request=lambda: True)

        seen = []
        driver.capture_press({"frame": page.main_frame}, True)
        for req in (request("GET", base + "/receipt.aspx"), request("POST", base + "/other.aspx"),
                    request("POST", official_url(), frame=object())):
            driver.on_request(req)
            seen.append(driver.answered_submit())
        driver.on_request(request("GET", base + "/receipt.aspx", came_from=request("POST", official_url())))
        seen.append(driver.answered_submit())
        page.main_frame.url = official_url()  # The answer is the form again: a refusal.
        driver.on_navigated(page.main_frame)
        seen.append(driver.submit_armed())
        return seen

    assert asyncio.run(go()) == [False, False, False, True, False]


def test_a_number_any_page_showed_before_is_not_this_submission():
    """An "already registered" notice or a verification page shows a number; a receipt with that number later is
    not this submission's. A new number on the receipt is, while the press is within its window."""
    from app import official_portal

    async def go():
        sent = []

        async def send(event):
            sent.append(event)

        driver = OfficialDriver(StillPage(), None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged, driver.step = True, 3
        await driver.advance({"number": "UDYAM-MH-21-0099999", "on_form": True})
        driver.submit_started = driver.submit_pressed = time.monotonic()
        driver.receipt_load = driver.navigations
        await driver.advance({"number": "UDYAM-MH-21-0012348"})  # The site never answered the Submit: not announced.
        driver.answered = time.monotonic()
        await driver.advance({"number": "UDYAM-MH-21-0099999"})  # The old number: not announced.
        await driver.advance({"number": "UDYAM-MH-21-0012345", "on_form": True})  # On the form: never.
        driver.submit_started -= official_portal.RECEIPT_WINDOW + 1
        await driver.advance({"number": "UDYAM-MH-21-0012347"})  # The page loaded in time, the number came late.
        driver.submit_started = driver.submit_pressed = driver.answered = time.monotonic()
        await driver.advance({"number": "UDYAM-MH-21-0012346"})
        return [e["data"] for e in sent]

    assert asyncio.run(go()) == [{"type": "submitted", "official": True, "urn": "UDYAM-MH-21-0012346"}]


def test_a_later_page_in_the_same_chain_with_another_number_still_gets_through():
    """Each number is only one to check on the site, so showing the first does not take the press back: the real
    receipt that loads next, with another number, is shown too. A number already shown is not shown again."""
    async def go():
        sent = []

        async def send(event):
            sent.append(event)

        driver = OfficialDriver(StillPage(), None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.acknowledged, driver.step = True, 3
        driver.submit_started = driver.submit_pressed = driver.answered = time.monotonic()
        driver.receipt_load = driver.navigations
        await driver.advance({"number": "UDYAM-MH-21-0077777"})  # A page the site opened on its own.
        await driver.advance({"number": "UDYAM-MH-21-0077777"})  # Read again a second later.
        driver.navigations += 1
        driver.receipt_load = driver.navigations
        await driver.advance({"number": "UDYAM-MH-21-0012345"})  # The real receipt, next in the chain.
        return [e["data"]["urn"] for e in sent]

    assert asyncio.run(go()) == ["UDYAM-MH-21-0077777", "UDYAM-MH-21-0012345"]


def test_a_fill_held_off_the_acknowledged_form_keeps_its_identity_revision():
    """A fill held until the phone acknowledges the form is retried with the revision it came with, so the
    OTP is still bound to the exact Aadhaar details on screen."""
    async def send(_event):
        return None

    async def go():
        driver = OfficialDriver(StillPage(), None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        await driver.fill("aadhaar", "234567890124", "number-v1")  # Not acknowledged yet: held.
        held = dict(driver.held)
        driver.acknowledged = True
        await driver.advance({})
        return held, [driver.jobs.get_nowait() for _ in range(driver.jobs.qsize())], driver.held

    held, jobs, left = asyncio.run(go())
    job = {"type": "portal_fill", "name": "aadhaar", "value": "234567890124", "revision": "number-v1"}
    assert held == {"aadhaar": job} and jobs == [job]
    assert left == {}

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
            self.acknowledged, self.at, self.held, self.navigations = False, origin(start), {}, 0
            self.form, self.submit_pressed, self.submit_started, self.receipt_load = "", None, None, None
            self.answered = None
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


def test_page_results_count_only_on_the_acknowledged_form(monkeypatch):
    """Nothing the page shows is relayed unless the phone acknowledged it: a receipt number on an
    unacknowledged page is never a submission, and a read that a page load cut across is dropped."""
    from types import SimpleNamespace

    from app import official_portal

    sent = []

    async def send(event):
        sent.append(event)

    class LoadingPage(StillPage):
        main_frame = SimpleNamespace(url=official_url())

        async def evaluate(self, script, arg=None):  # A load lands while the watcher reads the page.
            self.driver.on_navigated(self.main_frame)
            return {"otp_sent": True}

    async def go():
        driver = OfficialDriver(StillPage(), None, send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        driver.step = 3
        await driver.advance({"number": "UDYAM-MH-21-0012345"})  # Not acknowledged.
        driver.page, driver.acknowledged = LoadingPage(), True
        driver.page.driver = driver
        watcher = asyncio.create_task(driver._watch())
        await asyncio.sleep(0.1)
        watcher.cancel()

    monkeypatch.setattr(official_portal, "WATCH_EVERY", 0.01)
    asyncio.run(go())
    assert sent == []


def test_a_reset_during_one_read_of_the_page_makes_the_rest_of_that_read_stale():
    """One read showed the OTP verified and PAN validated. A Reset lands while the OTP result is being relayed:
    the PAN result from that same read was of the page the Reset replaced, so it is not relayed at all."""
    from types import SimpleNamespace

    sent = []

    class Driver(OfficialDriver):
        def __init__(self):
            self.relayed, self.generation, self.step, self.held = set(), 0, 1, {}
            self.challenge_revision, self.seen_numbers, self.last_issue = {"aadhaar": "r1"}, set(), None

        def on_acknowledged_host(self):
            return True

        async def send(self, event):
            sent.append(event)
            self.generation += 1  # The Reset runs while this relay is on its way.

    driver = Driver()
    asyncio.run(driver.advance({"otp_verified": True, "pan_validated": True, "notices": []}, 0))
    assert [e["data"]["type"] for e in sent] == ["otp_verified"]
    assert sent[0]["page"] == (driver, 0) and driver.step == 2 and "pan_validated" not in driver.relayed
