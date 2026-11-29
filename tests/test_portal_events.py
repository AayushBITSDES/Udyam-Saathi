import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agent import Agent
from app.main import BadMessage, app, handle, run_messages
from app.redact import redact
from app.session import Session


class FakeResponses:
    def __init__(self, *replies):
        self.calls = []
        self.replies = iter(replies)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return next(self.replies)


def test_submitted_portal_event_clears_otp_expected():
    responses = FakeResponses(
        SimpleNamespace(output=[], output_text="Application submitted."),
        SimpleNamespace(output=[], output_text="Got your PIN."),
    )
    agent = Agent(SimpleNamespace(responses=responses))
    session = Session()
    session.store_vault("aadhaar", "234567890124")
    events = []

    async def send(event):
        events.append(event)

    async def run():
        await handle(session, send, agent, None, {"type": "portal_event", "event": "otp_sent"})
        assert session.awaiting_otp is True
        assert session.otp_verified is False
        assert session.otp_expected is True

        await handle(session, send, agent, None, {"type": "portal_event", "event": "submitted"})
        assert session.awaiting_otp is False
        assert session.otp_verified is True
        assert session.otp_expected is False

        # A 6-digit number after submission must not be treated as an expected OTP.
        await agent.turn(session, send, "My PIN is 421301", owner_text=True)

    asyncio.run(run())
    transcripts = [e["text"] for e in events if e["type"] == "transcript"]
    assert transcripts == ["My PIN is 421301"]
    assert redact("421301", otp_expected=session.otp_expected)[1] == set()


def test_pan_validated_portal_event_feeds_model_and_rejects_missing_ok():
    responses = FakeResponses(
        SimpleNamespace(output=[], output_text="PAN verified on the portal."),
        SimpleNamespace(output=[], output_text="Please tick PAN consent."),
    )
    agent = Agent(SimpleNamespace(responses=responses))
    session = Session()
    events = []

    async def send(event):
        events.append(event)

    async def run():
        await handle(session, send, agent, None, {"type": "portal_event", "event": "pan_validated", "ok": True})
        await handle(
            session, send, agent, None,
            {"type": "portal_event", "event": "pan_validated", "ok": False, "reason": "PAN consent checkbox is not ticked."},
        )
        try:
            await handle(session, send, agent, None, {"type": "portal_event", "event": "pan_validated"})
            raise AssertionError("Expected BadMessage when ok is missing")
        except BadMessage:
            pass

    asyncio.run(run())
    first_input = json.dumps(responses.calls[0]["input"], ensure_ascii=False)
    second_input = json.dumps(responses.calls[1]["input"], ensure_ascii=False)
    assert "[PAN was validated on the portal.]" in first_input
    assert "[PAN validation failed on the portal: PAN consent checkbox is not ticked.]" in second_input


def test_pan_validated_ignored_cleanly_in_demo_mode():
    session = Session(demo=True)
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(handle(
        session, send, Agent(None), None,
        {"type": "portal_event", "event": "pan_validated", "ok": True},
    ))
    assert events == []


def test_websocket_echoes_message_id_on_transcript_and_errors(monkeypatch):
    for name in ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["type"] == "hello"

            socket.send_json({"type": "audio", "id": "a-1"})
            assert socket.receive_json() == {"type": "error", "message": "Sarvam key not set", "id": "a-1"}

            socket.send_json({"type": "user_text", "text": "   ", "id": "m-bad"})
            assert socket.receive_json() == {"type": "thinking", "on": True}
            assert socket.receive_json() == {"type": "thinking", "on": False}
            assert socket.receive_json() == {
                "type": "error",
                "message": "This message is missing a required value.",
                "id": "m-bad",
            }

            socket.send_json({"type": "user_text", "text": "Hello", "id": "m-ok"})
            assert socket.receive_json() == {"type": "thinking", "on": True}
            transcript = socket.receive_json()
            assert transcript == {"type": "transcript", "text": "Hello", "id": "m-ok"}
            assert socket.receive_json()["type"] == "assistant"
            assert socket.receive_json() == {"type": "thinking", "on": False}


def test_run_messages_echoes_id_on_openai_error():
    class FailingResponses:
        async def create(self, **kwargs):
            from openai import APIConnectionError
            raise APIConnectionError(request=None)

    agent = Agent(SimpleNamespace(responses=FailingResponses()))
    session = Session()
    events = []

    async def send(event):
        events.append(event)

    async def run():
        queue: asyncio.Queue = asyncio.Queue()
        await queue.put({"type": "user_text", "text": "Namaste", "id": "turn-1"})
        task = asyncio.create_task(run_messages(queue, session, send, agent, None))
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(run())
    assert {"type": "transcript", "text": "Namaste", "id": "turn-1"} in events
    assert {"type": "error", "message": "The AI couldn't reply. Please try again.", "id": "turn-1"} in events
