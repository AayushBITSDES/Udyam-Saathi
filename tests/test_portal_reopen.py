"""Browser mode with a fake browser: the form closing, the owner reopening it, and what is refilled."""

import asyncio
import base64

import pytest

from app import main
from app.browser_portal import PortalDriver
from app.session import Fact, Session
from app.tools import ToolRunner
from tests.conftest import ScriptedSpeech, calls, function_call, has_fill, make_agent, say, send_turn
from tests.test_browser_portal import FakeCdp, FakePage, driver_for, run
from tests.test_speech import FRAME, LiveSpeech, final, partial, speech_start, until

# ------------------------------------------------------------------------------------------------------------
# A closed page tells the owner; a reopened one refills only confirmed values and never the other kind of form.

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
        socket.send_json({"type": "portal_ready", "target": "practice"})  # The phone acknowledges the new form.

        turn_events = send_turn(socket, "user_text", text="ab kya karein")

    assert reopen_events[0] == {"type": "portal_mode", "mode": "browser"}
    refilled = {(e["name"], e["value"]) for e in reopen_events if e["type"] == "portal_fill"}
    assert refilled == {("name", "Sunita Devi"), ("gender", "Female"), ("aadhaar", "XXXX XXXX 0124")}
    assert any("234567890124" in str(entry) for entry in drivers[1].page.log)  # The form got the number itself.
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
    assert has_fill([fill], "gender", "Male")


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
        socket.send_json({"type": "portal_ready", "target": "practice"})  # The phone acknowledges the new form.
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
    with ws_client(agent, ScriptedSpeech(fields={"aadhaar": "234567890124", "name": "Sunita Devi"})) as client, \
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
    with ws_client(agent, ScriptedSpeech(fields={"aadhaar": "234567890124", "name": "Sunita Devi"})) as client, \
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
        socket.send_json({"type": "user_text", "text": "Sunita", "id": "m1"})  # The new form is still opening.
        refused = socket.receive_json()
        socket.send_json({"type": "reset"})
        client.portal.call(reset_seen.wait)
        client.portal.call(launch.set)
        assert socket.receive_json() == {"type": "reset_done"}
        assert socket.receive_json() == {"type": "portal_mode", "mode": "iframe"}
        socket.send_json({"type": "portal_ready", "target": "practice"})  # The phone acknowledges the new form.
        after = send_turn(socket, "user_text", text="hello")
    assert refused["type"] == "error" and refused["id"] == "m1"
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


def test_a_message_sent_after_reopen_waits_for_the_new_form(ws_client, monkeypatch):
    """Reopen form locks the destination as soon as the server accepts it, so a message the owner sends before
    the new form is shown is refused, never applied to that form."""
    resume = asyncio.Event()
    send_json = main.WebSocket.send_json

    async def paused_send(socket, data, mode="text"):  # The first turn is still busy when Reopen form is pressed.
        await send_json(socket, data, mode)
        if data.get("type") == "transcript" and data.get("text") == "first":
            await resume.wait()

    async def fake_open(host, base, send, send_bytes, kind=None):
        return main.OfficialDriver(FakePage(), FakeCdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setattr(main, "open_driver", fake_open)
    monkeypatch.setattr(main.WebSocket, "send_json", paused_send)
    agent, responses = make_agent(say("One."), say("Three."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        mode = socket.receive_json()
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": mode["hostname"]})
        socket.send_json({"type": "user_text", "text": "first"})
        socket.send_json({"type": "portal_reopen"})
        socket.send_json({"type": "user_text", "text": "second", "id": "m2"})
        seen = []
        while not (seen and seen[-1].get("id") == "m2"):
            seen.append(socket.receive_json())
        client.portal.call(resume.set)
        while (event := socket.receive_json()).get("type") != "portal_mode":
            seen.append(event)
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": event["hostname"]})
        seen += send_turn(socket, "user_text", text="third")
    assert seen[-1 - [e.get("id") for e in reversed(seen)].index("m2")]["type"] == "error"
    assert not any(e.get("type") == "transcript" and e.get("text") == "second" for e in seen)
    assert any(e.get("type") == "transcript" and e.get("text") == "third" for e in seen)
    assert "second" not in str(responses.calls)


def practice_reopen(monkeypatch):
    """Practice browser mode whose first page the test closes."""
    first_page = FakePage()

    async def fake_open(host, base, send, send_bytes, kind=None):
        return PortalDriver(FakePage() if first_page.closed else first_page, FakeCdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "practice")
    monkeypatch.setattr(main, "open_driver", fake_open)
    return first_page


@pytest.mark.parametrize("reset", [False, True])
def test_speech_begun_for_the_old_form_never_reaches_the_new_one(ws_client, monkeypatch, reset):
    """A reopen replaces the speech-to-text connection: whatever it heard for the old form (even finals it sends
    while its close is still in flight) is never read, and audio sent while the destination is locked is dropped.
    The close runs even when the end message fails, a Reset while it is in flight still lets it finish, and no
    new connection follows the Reset."""
    first_page = practice_reopen(monkeypatch)
    speech = LiveSpeech({1: [speech_start(), partial("Sunita")]})
    agent, responses = make_agent(say("Hi."))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.receive_json()  # portal_mode
        socket.send_json({"type": "portal_ready", "target": "practice"})
        socket.send_json({"type": "live_start"})
        socket.send_json({"type": "live_audio", "b64": FRAME})
        seen = until(socket, lambda e: e.get("type") == "live_partial" and e.get("text") == "Sunita")
        old = speech.conns[0]
        close, closing, closed = old.close, asyncio.Event(), asyncio.Event()

        async def slow_close():  # Sarvam sends two late finals before the close completes.
            closing.set()
            for _ in range(2):
                old.events_out.put_nowait(final("Sunita Devi"))
            await asyncio.sleep(0.2)
            await close()
            closed.set()

        old.close, send = slow_close, old.send

        async def failing_send(event):  # The end message fails: the close is still tried.
            if event["event"] == "end":
                raise ConnectionError
            await send(event)

        old.send = failing_send
        client.portal.call(first_page.close)
        seen += until(socket, lambda e: e == {"type": "portal_closed"})
        socket.send_json({"type": "portal_reopen"})
        socket.send_json({"type": "live_audio", "b64": FRAME})  # Locked: dropped, not an error.
        if reset:
            client.portal.call(asyncio.wait_for, closing.wait(), 2)
            socket.send_json({"type": "reset"})
            client.portal.call(asyncio.wait_for, closed.wait(), 2)
            assert len(speech.conns) == 1
            return
        for _ in range(2):  # The new form, and the new connection, in either order.
            seen += until(socket, lambda e: e.get("type") == "portal_mode" or e == {"type": "live_state", "on": True})
        new = speech.conns[1]
        new.script = {1: [speech_start(), partial("hello"), final("hello")]}
        socket.send_json({"type": "portal_ready", "target": "practice"})
        socket.send_json({"type": "live_audio", "b64": FRAME})
        seen += until(socket, lambda e: e == {"type": "thinking", "on": False})
    assert [e["text"] for e in seen if e["type"] == "transcript"] == ["hello"]
    assert old.closed and new.frames == 1  # Nothing sent while locked reached either connection.
    assert not any(e["type"] == "error" for e in seen)
    assert "Sunita" not in str(responses.calls)


def test_a_reopen_the_full_queue_drops_leaves_the_form_closed_and_input_open(ws_client, monkeypatch):
    resume = asyncio.Event()
    send_json = main.WebSocket.send_json

    async def paused_send(socket, data, mode="text"):  # The first turn holds the worker while the queue fills.
        await send_json(socket, data, mode)
        if data.get("type") == "transcript" and data.get("text") == "first":
            await resume.wait()

    first_page = practice_reopen(monkeypatch)
    monkeypatch.setattr(main.WebSocket, "send_json", paused_send)
    monkeypatch.setenv("MAX_TURNS", "10")
    agent, _ = make_agent(*[say("Ok.") for _ in range(10)])
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.receive_json()
        socket.send_json({"type": "portal_ready", "target": "practice"})
        client.portal.call(first_page.close)
        until(socket, lambda e: e == {"type": "portal_closed"})
        socket.send_json({"type": "user_text", "text": "first"})
        until(socket, lambda e: e.get("type") == "transcript")
        for n in range(8):
            socket.send_json({"type": "user_text", "text": f"queued {n}"})
        socket.send_json({"type": "portal_reopen"})
        dropped = until(socket, lambda e: e == {"type": "portal_closed"})
        client.portal.call(resume.set)
        for _ in range(9):
            until(socket, lambda e: e == {"type": "thinking", "on": False})
        after = send_turn(socket, "user_text", text="still open")
        socket.send_json({"type": "user_text", "text": "over the limit"})
        capped = until(socket, lambda e: e.get("type") == "error")
        socket.send_json({"type": "portal_reopen"})  # At the turn limit, a reopen still reopens.
        reopened = until(socket, lambda e: e.get("type") in ("portal_mode", "error"))
    assert any(e["type"] == "error" and "try again" in e["message"] for e in dropped)
    assert "limit" in capped[-1]["message"] and reopened[-1]["type"] == "portal_mode"
    assert any(e.get("type") == "transcript" and e.get("text") == "still open" for e in after)
