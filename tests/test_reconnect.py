"""A dropped connection: the phone comes back to the same conversation, gets once what it missed, and can still
confirm a card it was shown before the drop. A phone that comes back too late, or with a count that was never
sent, starts a new conversation as before."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from app import link as link_module
from app import main
from app.browser_portal import PortalDriver
from app.agent import Agent
from app.link import LINKS, Link, Resumed
from tests.conftest import FakeResponses, calls, function_call, make_agent, say, send_turn
from tests.test_browser_portal import FakeCdp, FakePage

CHECK = "Please check the business name."


def scripted():
    return make_agent(
        calls(
            function_call("save_field", name="organisation_type", value="Proprietary"),
            function_call("save_field", name="business_name", value="Sunita Catering"),
            function_call("read_back", names=["business_name"]),
        ),
        say(CHECK),
        say("Saved."),
        say("Next, your mobile number."),
    )


def back(hello, seen, extra=""):
    """The phone's reconnect: its count in the URL, its token only in the handshake."""
    return {"url": f"/ws?seen={seen}{extra}", "subprotocols": ["udyam1", f"udyam-resume.{hello['resume']}"]}


def until_quiet(socket):
    """The events of the turn under way, through its thinking-off."""
    events = []
    while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
        events.append(event)
    return events + [event]


def fills(events):
    return {(e["name"], e["value"]) for e in events if e["type"] == "portal_fill"}


def test_the_phone_comes_back_to_the_same_conversation_and_its_card_still_confirms(ws_client):
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")
        card = next(e for e in turn if e["type"] == "readback")
        assert ("organisation_type", "Proprietary") in fills(turn)
        first.close(1001)  # The network goes; the phone had everything so far.
        with client.websocket_connect(**back(hello, 1 + len(turn))) as second:
            again = second.receive_json()
            assert again == {**hello, "resumed": True}
            tapped = send_turn(second, "readback_yes", card=card["id"])
    assert {"type": "readback_confirmed", "id": card["id"]} in tapped
    assert ("business_name", "Sunita Catering") in fills(tapped)
    assert not [e for e in tapped if e["type"] == "readback"]  # Nothing from before the drop came again.


def test_what_the_phone_missed_comes_again_once_and_in_order(ws_client):
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")
        card = next(e for e in turn if e["type"] == "readback")
        first.close(1001)
        with client.websocket_connect(**back(hello, 3)) as second:  # It got the hello and two events only.
            assert second.receive_json()["resumed"] is True
            assert [second.receive_json() for _ in turn[2:]] == turn[2:]
            tapped = send_turn(second, "readback_yes", card=card["id"])
            seen = 1 + len(turn) + len(tapped)
            second.close(1001)
            with client.websocket_connect(**back(hello, seen)) as third:  # It had everything: nothing comes again.
                assert third.receive_json()["resumed"] is True
                last = send_turn(third, "user_text", text="aage")
    assert tapped[0]["type"] != "readback" and ("business_name", "Sunita Catering") in fills(tapped)
    assert [e["type"] for e in last if e["type"] in ("readback", "portal_fill", "readback_confirmed")] == []
    assert any(e.get("text") == "Next, your mobile number." for e in last if e["type"] == "assistant")


def test_a_reply_that_lands_while_the_phone_is_away_is_sent_when_it_comes_back(ws_client):
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        first.send_json({"type": "user_text", "text": "proprietary, Sunita Catering", "id": "m1"})
        first.close(1001)  # Gone before any of the answer arrived.
        time.sleep(0.3)
        with client.websocket_connect(**back(hello, 1)) as second:
            assert second.receive_json()["resumed"] is True
            missed = until_quiet(second)
            card = next(e for e in missed if e["type"] == "readback")
            tapped = send_turn(second, "readback_yes", card=card["id"])
    assert any(e["type"] == "assistant" and e["text"] == CHECK for e in missed)
    assert ("organisation_type", "Proprietary") in fills(missed)
    assert ("business_name", "Sunita Catering") in fills(tapped)


def test_a_phone_whose_old_socket_still_looks_open_takes_over_from_it(ws_client):
    """Hall wifi drops: the phone notices first and comes back while the server still holds the old socket."""
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")
        card = next(e for e in turn if e["type"] == "readback")
        with client.websocket_connect(**back(hello, 1 + len(turn))) as second:
            assert second.receive_json()["resumed"] is True
            with pytest.raises(WebSocketDisconnect):
                first.receive_json()  # The server let the old socket go.
            tapped = send_turn(second, "readback_yes", card=card["id"])
    assert ("business_name", "Sunita Catering") in fills(tapped)


def test_too_late_a_goodbye_or_a_count_never_sent_starts_a_new_conversation(ws_client, monkeypatch):
    monkeypatch.setenv("RESUME_SECONDS", "0.3")
    agent, _ = scripted()
    with ws_client(agent) as client:
        with client.websocket_connect("/ws") as first:
            late = first.receive_json()
            first.close(1001)
            time.sleep(0.8)  # Longer than RESUME_SECONDS: the conversation has ended.
            assert late["resume"] not in LINKS
            with client.websocket_connect(**back(late, 1)) as second:
                fresh = second.receive_json()
        assert "resumed" not in fresh and fresh["resume"] != late["resume"]

        with client.websocket_connect("/ws") as first:
            hello = first.receive_json()
            for path in (back(hello, -1), back(hello, "x"), back(hello, "²"), back({"resume": "nope"}, 1)):  # Not a count, or not a conversation: never offered.
                with client.websocket_connect(**path) as other:
                    assert "resumed" not in other.receive_json()
            turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")  # The first one carries on.
            assert any(e["type"] == "readback" for e in turn)
            first.close(1000)  # Said goodbye: nobody comes back to it.
            gone(hello)


def gone(hello):
    for _ in range(50):
        if hello["resume"] not in LINKS:
            return
        time.sleep(0.02)
    assert hello["resume"] not in LINKS


def test_a_count_the_server_cannot_answer_ends_that_conversation_and_starts_a_new_one(ws_client):
    """The phone that holds the token came back with a count beyond what was sent (or asked to start afresh after
    a Reset): it starts a new conversation, so the old one ends now instead of holding a place for two minutes."""
    agent, _ = scripted()
    with ws_client(agent) as client:
        for path in (lambda hello: back(hello, 99), lambda hello: back(hello, 0, "&fresh=1")):
            with client.websocket_connect("/ws") as first:
                hello = first.receive_json()
                with client.websocket_connect(**path(hello)) as second:
                    fresh = second.receive_json()
                    assert "resumed" not in fresh and fresh["resume"] != hello["resume"]
                    gone(hello)
                    with pytest.raises(WebSocketDisconnect):  # Its old socket, though it looked open, is closed.
                        first.receive_json()
                    turn = send_turn(second, "user_text", text="proprietary, Sunita Catering")  # The new one works.
                    assert any(e["type"] == "assistant" for e in turn)


def test_resume_can_be_turned_off_and_still_needs_the_access_code(ws_client, monkeypatch):
    agent, _ = make_agent()
    with ws_client(agent) as client:
        monkeypatch.setenv("RESUME_SECONDS", "0")
        with client.websocket_connect("/ws") as socket:
            assert "resume" not in socket.receive_json()
        monkeypatch.setenv("RESUME_SECONDS", "60")
        monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
        with client.websocket_connect("/ws?code=tiffin-42") as first:
            hello = first.receive_json()
            with client.websocket_connect(**back(hello, 1)) as stranger:  # The token alone is not enough.
                assert stranger.receive_json()["message"] == "This link needs a valid access code."
                with pytest.raises(WebSocketDisconnect):
                    stranger.receive_json()
            first.close(1001)
            with client.websocket_connect(**back(hello, 1, "&code=tiffin-42")) as second:
                assert second.receive_json()["resumed"] is True


def test_a_send_that_stalls_closes_the_socket_so_the_phone_comes_back_for_it(ws_client, monkeypatch):
    """A big reply on congested wifi: the send times out. The socket is closed, so the phone notices, comes back
    and gets the reply, instead of sitting on an open socket that the server no longer writes to."""
    monkeypatch.setattr(link_module, "SEND_SECONDS", 0.2)
    sockets = []
    original = WebSocket.send_json

    async def send_json(self, data, mode="text"):
        sockets.append(self)
        if data.get("type") == "readback" and not getattr(self, "stalled", False):
            self.stalled = True
            await asyncio.sleep(2)
        return await original(self, data, mode)

    monkeypatch.setattr(WebSocket, "send_json", send_json)
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        first.send_json({"type": "user_text", "text": "proprietary, Sunita Catering"})
        stalled = None
        for _ in range(150):
            stalled = next((s for s in sockets if getattr(s, "stalled", False)), None)
            if stalled is not None and stalled.application_state == WebSocketState.DISCONNECTED:
                break
            time.sleep(0.02)
        assert stalled is not None and stalled.application_state == WebSocketState.DISCONNECTED
        got = []
        with pytest.raises(WebSocketDisconnect):
            while True:
                got.append(first.receive_json())
        assert not [e for e in got if e["type"] == "readback"]
        first.close(1000)  # A browser answers the server's close with the same code: still not a goodbye.
        with client.websocket_connect(**back(hello, 1 + len(got))) as second:
            assert second.receive_json()["resumed"] is True
            missed = until_quiet(second)
            card = next(e for e in missed if e["type"] == "readback")
            tapped = send_turn(second, "readback_yes", card=card["id"])
    assert ("business_name", "Sunita Catering") in fills(tapped)


def test_after_a_reset_nothing_from_before_it_comes_again(ws_client):
    agent, _ = make_agent(
        calls(function_call("save_field", name="organisation_type", value="Proprietary")), say("Name?"), say("Namaste"),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn = send_turn(first, "user_text", text="proprietary")
        first.send_json({"type": "reset"})
        first.send_json({"type": "nonsense"})  # Answered at once, after what the Reset sends.
        assert first.receive_json() == {"type": "reset_done"}  # The phone knows the server reset too.
        assert first.receive_json()["message"] == "Unrecognized message type."
        fresh = send_turn(first, "user_text", text="namaste")
        first.close(1001)
        with client.websocket_connect(**back(hello, 1 + len(turn) + 2 + len(fresh))) as second:
            assert second.receive_json()["resumed"] is True
            second.close(1001)
        with client.websocket_connect(**back(hello, 1)) as stale:  # It missed the Reset: no old fill comes back.
            assert "resumed" not in stale.receive_json()
    assert ("organisation_type", "Proprietary") in fills(turn)


BANK = "50100234567891"


def bank_fill(client_socket):
    """The bank account typed in the secure box, on its way to the form."""
    turn = send_turn(client_socket, "secure_value", kind="bank_account", value=BANK)
    return turn, next(e for e in turn if e["type"] == "portal_fill" and e["name"] == "bank_account")


def test_the_token_in_the_url_brings_nothing_back(ws_client):
    """URLs end up in proxy logs, so a token read there must open nothing."""
    agent, _ = make_agent(say("Thanks."), say("Next."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        bank_fill(first)
        with client.websocket_connect(f"/ws?resume={hello['resume']}&seen=1") as other:
            assert "resumed" not in other.receive_json()
        assert send_turn(first, "user_text", text="next")  # The phone never noticed.


def test_a_number_the_form_has_is_never_sent_again(ws_client):
    agent, _ = make_agent(say("Thanks."), say("Next."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn, fill = bank_fill(first)
        assert fill["value"] == BANK
        link = LINKS[hello["resume"]]
        assert any(BANK in text for _, text, _ in link.kept)
        first.send_json({"type": "portal_fill_ack", "fill": fill["fill"], "name": "bank_account", "ok": True})
        first.send_json({"type": "nonsense"})
        assert first.receive_json()["message"] == "Unrecognized message type."
        assert not any(BANK in text for _, text, _ in link.kept) and not link.fills

        # Someone else with the token cannot know the count: too low, and the phone's conversation is left alone.
        with client.websocket_connect(**back(hello, 1)) as thief:
            fresh = thief.receive_json()
            assert "resumed" not in fresh and fresh["resume"] != hello["resume"]
        later = send_turn(first, "user_text", text="next")
        assert any(e["type"] == "assistant" and e["text"] == "Next." for e in later)

        first.close(1001)  # The phone itself still comes back as before.
        with client.websocket_connect(**back(hello, 1 + len(turn) + 1 + len(later))) as second:
            assert second.receive_json()["resumed"] is True


def test_a_number_the_phone_missed_still_reaches_the_form(ws_client):
    agent, _ = make_agent(say("Thanks."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn, _ = bank_fill(first)
        first.close(1001)
        with client.websocket_connect(**back(hello, 1)) as second:
            assert second.receive_json()["resumed"] is True
            assert [second.receive_json() for _ in turn] == turn


class GoneSocket:
    """A socket whose sends fail: the phone's connection dropped again at once."""

    async def send_json(self, data, mode="text"):
        raise WebSocketDisconnect(1006)

    send_text = send_json

    async def close(self, code=1000):
        pass


class OpenSocket:
    def __init__(self, messages=()):
        self.messages, self.sent = list(messages), []

    async def receive_json(self):
        if self.messages:
            return self.messages.pop(0)
        await asyncio.Event().wait()

    async def send_json(self, data, mode="text"):
        self.sent.append(data)

    async def send_text(self, text):
        self.sent.append(text)

    async def close(self, code=1000):
        pass


def test_a_return_that_fails_at_once_does_not_make_the_conversation_wait_longer(monkeypatch):
    monkeypatch.setenv("RESUME_SECONDS", "0.4")

    async def go():
        link = Link(GoneSocket(), lambda: {"type": "hello"})
        await link.send({"type": "hello"})
        loop = asyncio.get_running_loop()
        start = loop.time()
        waiting = asyncio.create_task(link.wait_back())
        await asyncio.sleep(0.2)
        returning = asyncio.create_task(link.offer(GoneSocket(), 1))  # Taken, and lost on the first send.
        back_again = await waiting
        waited = loop.time() - start
        link.finish()
        assert await returning
        return back_again, waited

    back_again, waited = asyncio.run(go())
    assert back_again is False and waited < 0.6


def test_a_message_that_arrives_with_the_phones_return_is_still_handled(monkeypatch):
    monkeypatch.setenv("RESUME_SECONDS", "5")

    async def go():
        link = Link(OpenSocket([{"type": "user_text", "text": "haan"}]), lambda: {"type": "hello"})
        await link.send({"type": "hello"})
        new = OpenSocket()
        returning = asyncio.create_task(link.offer(new, 1))
        await asyncio.sleep(0)  # The new socket is waiting before the old one's message is read.
        first = await link.receive()
        with pytest.raises(Resumed):
            await link.receive()
        link.finish()
        await returning
        return first, new.sent

    first, sent = asyncio.run(go())
    assert first == {"type": "user_text", "text": "haan"}
    assert sent == [{"type": "hello", "resume": sent[0]["resume"], "resumed": True}]


def test_back_in_browser_mode_the_phone_gets_a_fresh_picture_of_the_portal(ws_client, monkeypatch):
    """The picture in flight when the wifi dropped never arrived, and the phone, back, is not asking for one:
    the server sends the portal as it is now."""
    import base64

    shots = iter([b"form", b"form now"])

    class Cdp(FakeCdp):
        async def send(self, method, params=None):
            await super().send(method, params)
            if method == "Page.captureScreenshot":
                return {"data": base64.b64encode(next(shots)).decode()}

    async def opened(host, base, send, send_bytes, kind=None):
        return PortalDriver(FakePage(), Cdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, _ = make_agent(say("Namaste"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        assert first.receive_json()["type"] == "portal_mode"
        assert first.receive_bytes().endswith(b"form")  # The first picture; the phone drops before drawing it.
        first.send_json({"type": "portal_ready", "target": "practice", "hostname": None})
        first.close(1001)
        with client.websocket_connect(**back(hello, 2)) as second:
            assert second.receive_json()["resumed"] is True
            time.sleep(0.3)  # Frames are paced; the turn below only marks a point after which none is due.
            second.send_json({"type": "user_text", "text": "namaste"})
            frames = []
            while (message := second.receive()).get("text") != '{"type":"thinking","on":false}':
                if message.get("bytes") is not None:
                    frames.append(message["bytes"])
    assert len(frames) == 1 and frames[0].endswith(b"form now")


def test_back_in_browser_mode_the_phone_is_shown_its_ready_form_again_before_its_picture(ws_client, monkeypatch):
    """The phone turned its portal picture off and forgot its destination when the socket closed. A practice
    form it had already acknowledged is announced again, or the portal stays blank after the return."""
    import base64

    class Cdp(FakeCdp):
        async def send(self, method, params=None):
            await super().send(method, params)
            if method == "Page.captureScreenshot":
                return {"data": base64.b64encode(b"form").decode()}

    async def opened(host, base, send, send_bytes, kind=None):
        return PortalDriver(FakePage(), Cdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, _ = make_agent(say("Namaste"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        mode = first.receive_json()
        assert mode == {"type": "portal_mode", "mode": "browser"}
        first.receive_bytes()
        first.send_json({"type": "portal_ready", "target": "practice", "hostname": None})
        send_turn(first, "user_text", text="namaste")  # The acknowledgement is in: the form is ready.
        first.close(1001)
        with client.websocket_connect(**back(hello, 2)) as second:
            assert second.receive_json()["resumed"] is True
            missed = second.receive_json()
            while missed["type"] != "thinking" or missed["on"] is not False:
                missed = second.receive_json()  # The turn sent before the drop comes again first.
            assert second.receive_json() == mode
            assert second.receive_bytes().endswith(b"form")


def test_back_on_the_official_setup_without_its_form_the_phone_is_shown_the_practice_form_again(ws_client, monkeypatch):
    """Chromium failed to open the real form, so the phone has the practice one. A resumed hello leaves the phone
    with no destination on the official setup, so the form is shown again and the phone can acknowledge it."""
    async def no_chromium(*args, **kwargs):
        raise RuntimeError("no chromium")

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setattr(main, "open_driver", no_chromium)
    agent, _ = make_agent(say("Namaste"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        mode = first.receive_json()
        assert mode == {"type": "portal_mode", "mode": "iframe"}
        first.close(1001)  # Its acknowledgement never arrived.
        with client.websocket_connect(**back(hello, 2)) as second:
            assert second.receive_json()["resumed"] is True
            second.send_json({"type": "nonsense"})  # Answered at once, after anything phone_back sends.
            assert second.receive_json() == mode
            assert second.receive_json()["message"] == "Unrecognized message type."
            second.send_json({"type": "portal_ready", "target": "practice", "hostname": None})
            turn = send_turn(second, "user_text", text="namaste")
    assert not any(e.get("message") == main.LOCKED for e in turn)
    assert any(e["type"] == "assistant" for e in turn)


def test_back_after_the_form_closed_the_phone_still_shows_it_closed(ws_client, monkeypatch):
    page = FakePage()

    async def fake_open(host, base, send, send_bytes, kind=None):
        return PortalDriver(page, FakeCdp(), send, send_bytes=send_bytes)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", fake_open)
    agent, _ = make_agent(say("Namaste"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        mode = first.receive_json()
        assert mode == {"type": "portal_mode", "mode": "browser"}
        client.portal.call(page.close)
        client.portal.call(asyncio.sleep, 0.05)
        turn = send_turn(first, "user_text", text="namaste")
        assert {"type": "portal_closed"} in turn
        first.close(1001)
        with client.websocket_connect(**back(hello, 2 + len(turn))) as second:
            assert second.receive_json()["resumed"] is True
            second.send_json({"type": "nonsense"})
            again = []
            while (event := second.receive_json()).get("message") != "Unrecognized message type.":
                again.append(event)
    # The form shown again (which unlocks the screen) is shown closed, with its Reopen button.
    assert again == [mode, {"type": "portal_closed"}]


class StuckSocket:
    """A socket to a phone that is gone but never reported it: reads, sends and the close all wait forever."""

    async def receive_json(self):
        await asyncio.Event().wait()

    send_json = close = receive_json


def test_a_stalled_send_to_a_phone_that_never_comes_back_ends_the_conversation_in_time(monkeypatch):
    """Uvicorn's close waits behind a full write buffer, and a dead phone may not be noticed for many minutes:
    the conversation (its portal page and vault) must still end RESUME_SECONDS after the stall."""
    monkeypatch.setenv("RESUME_SECONDS", "0.3")
    monkeypatch.setattr(link_module, "SEND_SECONDS", 0.1)

    async def go():
        link = Link(StuckSocket(), lambda: {"type": "hello"})
        receiving = asyncio.ensure_future(link.receive())
        await asyncio.sleep(0.05)  # The handler is waiting for the phone's next message.
        await link.send({"type": "assistant", "text": "a long reply"})  # Times out: the server gives up on it.
        assert link.socket is None
        done, _ = await asyncio.wait({receiving}, timeout=2)
        ended = receiving in done and isinstance(receiving.exception(), WebSocketDisconnect)
        receiving.cancel()
        back = await link.wait_back() if ended else None  # The time counts from the stall, not from here.
        link.finish()
        for task in list(link_module.CLOSING):
            task.cancel()
        return ended, back

    assert asyncio.run(go()) == (True, False)


def test_back_while_a_reopen_waits_its_turn_the_phone_waits_for_the_new_form(ws_client, monkeypatch):
    """Reopen was pressed during a reply, so it waits behind it with input locked. The phone, back, is not shown the
    old form as ready (or closed again): the new form's mode comes when the reopen runs."""
    page = FakePage()
    pages = [page, FakePage()]

    async def fake_open(host, base, send, send_bytes, kind=None):
        return PortalDriver(pages.pop(0), FakeCdp(), send, send_bytes=send_bytes)

    class Slow(FakeResponses):  # The second reply takes a while.
        async def create(self, **kwargs):
            if self.calls:
                await asyncio.sleep(1)
            return await super().create(**kwargs)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", fake_open)
    agent = Agent(SimpleNamespace(responses=Slow(say("Ok"), say("Namaste"))))
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello, mode = first.receive_json(), first.receive_json()
        client.portal.call(page.close)
        client.portal.call(asyncio.sleep, 0.05)
        got = send_turn(first, "user_text", text="check")
        assert {"type": "portal_closed"} in got
        first.send_json({"type": "user_text", "text": "namaste"})
        got.append(first.receive_json())  # Thinking: the slow reply is under way.
        first.send_json({"type": "portal_reopen"})  # Waits behind it.
        time.sleep(0.2)
        first.close(1001)
        with client.websocket_connect(**back(hello, 2 + len(got))) as second:
            assert second.receive_json()["resumed"] is True
            after = []
            while (event := second.receive_json()) != {"type": "thinking", "on": False}:
                after.append(event)
            after.append(second.receive_json())  # The reopen runs after the reply.
    assert got[-1] == {"type": "thinking", "on": True}
    assert [e for e in after if e["type"] in ("portal_mode", "portal_closed")] == [mode]
    assert after[-1] == mode


def test_an_otp_verification_sent_again_after_a_return_starts_no_second_turn():
    """The phone sends its last OTP result again after a drop, in case it never arrived. One that did arrive is
    already counted: nothing more happens."""
    from app.session import Session
    from app.turns import handle

    sent = []

    async def send(event):
        sent.append(event)

    session = Session()
    session.store_vault("aadhaar", "234567890124")
    session.otp_revisions = {"aadhaar": "r1"}
    assert session.verify_otp({"aadhaar": "r1"})
    asyncio.run(handle(session, send, Agent(None), None,
                       {"type": "portal_event", "event": "otp_verified", "revision": {"aadhaar": "r1"}}))
    assert session.otp_verified and sent == []


def test_an_otp_result_from_a_page_that_was_reopened_does_not_verify_the_new_one():
    """The phone kept the old practice page's OTP result. After a reopen the new page is not verified, and the
    old result, delivered late, matches nothing."""
    from app.session import Session

    session = Session()
    session.store_vault("aadhaar", "234567890124")
    old = dict(session.otp_revisions)
    assert session.verify_otp(old)
    session.clear_portal_approvals(reopened=True)
    assert not session.verify_otp(old) and not session.otp_verified and session.reverify_otp
    assert session.verify_otp(dict(session.otp_revisions))  # The new page's own result still counts.


def test_an_official_result_the_page_shows_while_the_phone_is_away_is_settled_without_its_echo(ws_client, monkeypatch):
    """The page validated PAN while the phone was away, and the phone's echo of that one-shot result never came.
    The server settles it from the page itself; an echo that does come is not counted again."""
    from app.official_portal import OfficialDriver

    drivers = []

    class ReadyDriver(OfficialDriver):
        def __init__(self, send):
            self.page = SimpleNamespace(url="https://registration.example/fixture")
            self.relayed, self.send = set(), send
            drivers.append(self)

        async def start_screencast(self):
            pass

        async def repaint(self):
            pass

        async def close(self):
            pass

    async def opened(host, base, send, send_frame, kind=None):
        return ReadyDriver(send)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setenv("PORTAL_OFFICIAL_URL", "https://registration.example/fixture")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, responses = make_agent(say("PAN is validated."), say("Again?"))
    ready = {"type": "portal_ready", "target": "official", "hostname": "registration.example"}
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        assert first.receive_json()["hostname"] == "registration.example"
        first.send_json(ready)
        first.send_json({"type": "nonsense"})  # Answered once the acknowledgement before it was handled.
        assert first.receive_json()["message"] == "Unrecognized message type."
        first.close(1001)
        client.portal.call(drivers[0].once, "pan_validated", {"type": "pan_validated", "ok": True})
        with client.websocket_connect(**back(hello, 3)) as second:
            assert second.receive_json()["resumed"] is True
            missed = []
            while (event := second.receive_json()).get("type") != "portal_mode":
                missed.append(event)
            second.send_json(ready)
            second.send_json({"type": "portal_event", "event": "pan_validated", "ok": True})  # A late echo.
            second.send_json({"type": "nonsense"})
            while (event := second.receive_json()).get("message") != "Unrecognized message type.":
                missed.append(event)
    assert any(e["type"] == "assistant" and "validated" in e["text"] for e in missed)
    assert len(responses.calls) == 1  # The echo started no second turn.


def test_a_page_result_never_waits_for_room_in_the_turn_queue():
    """Owner messages can fill the queue; a result read off the page is its only copy and still goes in."""
    queue = main.TurnQueue(max_messages=1)
    queue.put_nowait({"type": "user_text", "text": "one"})
    with pytest.raises(asyncio.QueueFull):
        queue.put_nowait({"type": "user_text", "text": "two"})
    queue.put_trusted({"type": "portal_event", "event": "pan_validated", "ok": True})
    assert queue.qsize() == 2 and queue.full()


def test_a_result_from_the_page_a_reset_replaced_never_reaches_the_new_conversation(ws_client, monkeypatch):
    """Reset keeps the official driver and queues its reset. A result it reads off the old page before that reset
    runs belongs to the conversation that was reset away; one from the fresh page counts."""
    from app.official_portal import OfficialDriver

    drivers = []

    class ReadyDriver(OfficialDriver):
        def __init__(self, send):
            self.page = SimpleNamespace(url="https://registration.example/fixture")
            self.relayed, self.send, self.generation = set(), send, 0
            drivers.append(self)

        def enqueue(self, event):
            pass  # Busy: the reset job has not run yet.

        async def start_screencast(self):
            pass

        async def close(self):
            pass

    async def opened(host, base, send, send_frame, kind=None):
        return ReadyDriver(send)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setenv("PORTAL_OFFICIAL_URL", "https://registration.example/fixture")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, responses = make_agent(say("PAN is validated."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        assert socket.receive_json()["type"] == "portal_mode"
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": "registration.example"})
        socket.send_json({"type": "reset"})
        while socket.receive_json()["type"] != "reset_done":
            pass
        client.portal.call(drivers[0].once, "pan_validated", {"type": "pan_validated", "ok": True})
        socket.send_json({"type": "nonsense"})
        while socket.receive_json().get("message") != "Unrecognized message type.":
            pass
        # Nor is anything else read off the old page shown in the new chat, a receipt number included.
        client.portal.call(drivers[0].once, "submitted:UDYAM-MH-01-0000001",
                           {"type": "submitted", "official": True, "urn": "UDYAM-MH-01-0000001"})
        socket.send_json({"type": "nonsense"})
        assert socket.receive_json().get("message") == "Unrecognized message type."
        assert len(responses.calls) == 0  # The old page's result started nothing.
        drivers[0].relayed.clear()
        drivers[0].generation = 1  # The reset ran: the fresh page's own result.
        client.portal.call(drivers[0].once, "pan_validated", {"type": "pan_validated", "ok": True})
        events = until_quiet(socket)
    assert any(e["type"] == "assistant" for e in events) and len(responses.calls) == 1


def test_two_resets_the_driver_merges_still_leave_the_fresh_page_counted(ws_client, monkeypatch):
    """Two Resets while the driver is busy: a newer reset job replaces the queued one, so the driver runs one.
    The job carries the generation it installs, so the fresh page's results are still the expected ones."""
    from app.official_portal import OfficialDriver

    drivers, jobs = [], []

    class BusyDriver(OfficialDriver):
        def __init__(self, send):
            self.page = SimpleNamespace(url="https://registration.example/fixture")
            self.relayed, self.send, self.generation = set(), send, 0
            drivers.append(self)

        def enqueue(self, event):
            jobs[:] = [event]  # A newer reset replaces the one still queued.

        async def start_screencast(self):
            pass

        async def close(self):
            pass

    async def opened(host, base, send, send_frame, kind=None):
        return BusyDriver(send)

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setenv("PORTAL_OFFICIAL_URL", "https://registration.example/fixture")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, responses = make_agent(say("PAN is validated."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        assert socket.receive_json()["type"] == "portal_mode"
        socket.send_json({"type": "portal_ready", "target": "official", "hostname": "registration.example"})
        for _ in range(2):
            socket.send_json({"type": "reset"})
            while socket.receive_json()["type"] != "reset_done":
                pass
        reset, = jobs
        drivers[0].relayed.clear()
        drivers[0].generation = reset["generation"]  # What the driver installs when it runs that one job.
        client.portal.call(drivers[0].once, "pan_validated", {"type": "pan_validated", "ok": True})
        events = until_quiet(socket)
    assert any(e["type"] == "assistant" for e in events) and len(responses.calls) == 1


def test_a_pan_answer_settles_its_ask_once():
    """The phone sends the form's last PAN answer again after a drop. One already settled, or for an ask this
    conversation never made (one from before a Reset), changes nothing and starts no turn."""
    from app.session import Session
    from app.turns import handle

    sent = []

    async def send(event):
        sent.append(event)

    session = Session()
    session.pan_requests.append(session.pan_revision())
    answer = {"type": "portal_event", "event": "pan_validated", "ok": True, "attempt": "a1"}
    asyncio.run(handle(session, send, Agent(None), None, answer))  # Never asked here (or already settled).
    assert sent == [] and not session.pan_validated and len(session.pan_requests) == 1
