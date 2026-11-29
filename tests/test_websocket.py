"""Keyless Demo, including live read-back taps, and WebSocket message IDs."""

import asyncio
from threading import Event
from types import SimpleNamespace

from openai import APIConnectionError

from app import main
from app.agent import Agent
from app.demo import run_demo
from app.fields import OPTIONAL_FIELDS
from app.tools import FIELDS
from tests.conftest import send_turn


def test_keyless_demo_fills_required_fields_after_approval_and_waits_for_owner(ws_client, monkeypatch):
    tap_returned = Event()
    planned_delays = []

    async def fast_demo(session, send):
        waiting_for_tap = False

        async def capture(event):
            nonlocal waiting_for_tap
            if event["type"] == "demo_tap_readback":
                waiting_for_tap = True
                tap_returned.clear()
            await send(event)

        async def skip_sleep(seconds):
            nonlocal waiting_for_tap
            planned_delays.append(seconds)
            if waiting_for_tap:
                if not await asyncio.to_thread(tap_returned.wait, 5):
                    raise TimeoutError("Demo did not confirm the tap from its WebSocket")
                waiting_for_tap = False

        await run_demo(session, capture, sleep=skip_sleep)

    monkeypatch.setattr(main, "run_demo", fast_demo)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        config = client.get("/api/config").json()
        assert config["llm"] is False and config["sarvam"] is False
        assert socket.receive_json() == {"type": "hello", "config": config}
        socket.send_json({"type": "demo"})
        events = []
        tapped = None
        while True:
            event = socket.receive_json()
            events.append(event)
            assert event["type"] != "error"
            if event["type"] == "demo_tap_readback":
                tapped = event["id"]
                socket.send_json({"type": "readback_yes", "card": tapped})
            if event["type"] == "readback_confirmed" and event["id"] == tapped:
                tap_returned.set()
            if event == {"type": "show_tab", "tab": "portal"} and any(
                e["type"] == "portal_fill" and e["name"] == "workers_female" for e in events
            ):
                break

        socket.send_json({"type": "portal_event", "event": "pan_validated", "ok": True})
        socket.send_json({"type": "portal_event", "event": "submitted"})
        socket.send_json({"type": "user_text", "text": "Hello", "id": "demo-message"})
        assert socket.receive_json() == {"type": "transcript", "text": "Hello", "id": "demo-message"}
        assert socket.receive_json()["type"] == "assistant"

    confirmed, filled, taps, cards = set(), set(), set(), set()
    for event in events:
        if event["type"] == "field" and event["status"] == "confirmed":
            confirmed.add(event["name"])
        elif event["type"] == "portal_fill":
            assert event["name"] in confirmed and event["name"] != "otp"
            filled.add(event["name"])
        elif event["type"] == "demo_tap_readback":
            taps.add(event["id"])
        elif event["type"] == "readback_confirmed":
            cards.add(event["id"])
    assert set(FIELDS) - OPTIONAL_FIELDS <= filled
    first_cards = [event["id"] for event in events if event["type"] == "readback"][:2]
    assert [event["id"] for event in events if event["type"] == "demo_tap_readback"] == first_cards
    assert len(taps) == 2 and taps <= cards
    assert sum(planned_delays) <= 135
    assert any(e["type"] == "transcript" and "शादियों और पार्टियों के लिए खाना" in e["text"] for e in events)
    assert {"type": "portal_fill", "name": "nic_code", "value": "56210 Event catering"} in events
    assert [e for e in events if e["type"] == "portal_action"] == [
        {"type": "portal_action", "action": action, "demo": True} for action in ("generate_otp", "validate_pan", "add_plant")
    ]


def test_message_id_is_preserved_on_success_and_error(ws_client):
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        for message_type, message_id in [("audio", "a-1"), ("document", "d-1")]:
            socket.send_json({"type": message_type, "id": message_id})
            error = socket.receive_json()
            assert error["type"] == "error" and error["id"] == message_id and "Sarvam" in error["message"]

        send_turn(socket, "user_text", text="", id="m-bad")
        error = socket.receive_json()
        assert error["type"] == "error" and error["id"] == "m-bad"

        events = send_turn(socket, "user_text", text="Hello", id="m-ok")
        assert {"type": "transcript", "text": "Hello", "id": "m-ok"} in events
        reply = next(event for event in events if event["type"] == "assistant")
        assert reply["lang"] == "en" and reply["audio_b64"] is None and "Demo" in reply["text"]


def test_provider_error_echoes_message_id_without_logging_text(ws_client, caplog):
    class FailingResponses:
        async def create(self, **kwargs):
            raise APIConnectionError(request=None, message="Private business details")

    agent = Agent(SimpleNamespace(responses=FailingResponses()))
    with caplog.at_level("INFO"), ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        events = send_turn(socket, "user_text", text="Private business details", id="turn-1")
        error = socket.receive_json()
    assert {"type": "transcript", "text": "Private business details", "id": "turn-1"} in events
    assert error["type"] == "error" and error["id"] == "turn-1"
    assert "ai_failed" in caplog.text
    assert "Private business details" not in caplog.text and "Private business details" not in error["message"]
