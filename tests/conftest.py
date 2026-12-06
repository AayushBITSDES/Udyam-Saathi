"""Scripted model and speech fakes shared by the suite."""

import asyncio
import json
import os
import socket
import threading
import time
from contextlib import contextmanager
from itertools import count
from types import SimpleNamespace

import anyio
import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from app.agent import Agent
from app.main import app

_call_seq = count()


async def _receive(self):
    # Starlette 0.41's test socket can lose a message sent between its empty check and its new Event, and the
    # test then waits forever (about 1 in 40,000 sessions). Checking again after making the Event closes the gap.
    while self._receive_queue.empty():
        self._queue_event = anyio.Event()
        if self._receive_queue.empty():
            await self._queue_event.wait()
    return self._receive_queue.get()


WebSocketTestSession._asgi_receive = _receive


def function_call(name, /, **args):
    return SimpleNamespace(
        type="function_call", name=name, call_id=f"call_{name}_{next(_call_seq)}",
        arguments=json.dumps(args),
    )


def say(text):
    return SimpleNamespace(output=[], output_text=text)


def calls(*tools):
    return SimpleNamespace(output=list(tools), output_text="")


def stream_events(response, chunk=6):
    """The Responses API stream for a scripted reply: item added, text deltas, completed."""
    items = list(response.output)
    if not any(item.type == "message" for item in items) and response.output_text:
        part = SimpleNamespace(type="output_text", text=response.output_text)
        items.append(SimpleNamespace(type="message", phase=None, content=[part]))
    for item in items:
        yield SimpleNamespace(type="response.output_item.added", item=item)
        if item.type == "message":
            text = "".join(getattr(part, "text", "") for part in item.content)
            for start in range(0, len(text), chunk):
                yield SimpleNamespace(type="response.output_text.delta", delta=text[start:start + chunk])
    yield SimpleNamespace(type="response.completed", response=response)


class FakeStream:
    def __init__(self, events):
        self.events = iter(events)
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        await asyncio.sleep(0)  # Let the receive loop run between deltas, as a real stream would.
        try:
            return next(self.events)
        except StopIteration:
            raise StopAsyncIteration from None

    async def close(self):
        self.closed = True


class FakeResponses:
    def __init__(self, *replies):
        self.calls = []
        self.replies = list(replies)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self.replies:
            raise AssertionError("scripted model ran out of replies")
        reply = self.replies.pop(0)
        return FakeStream(stream_events(reply)) if kwargs.get("stream") else reply


def make_agent(*replies):
    responses = FakeResponses(*replies)
    return Agent(SimpleNamespace(responses=responses)), responses


class ScriptedSpeech:
    def __init__(self, text="haan sahi hai", fields=None):
        self.text = text
        self.fields = fields or {}

    async def stt(self, audio, mime, lang=None, *, keyterms=()):
        self.heard = {"lang": lang, "keyterms": list(keyterms)}
        return self.text, "hi-IN"

    async def ocr(self, image, mime, kind):
        return dict(self.fields)

    async def tts(self, text, lang, codec="mp3"):
        return b""


@pytest.fixture
def ws_client(monkeypatch):
    for name in ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL"):
        monkeypatch.delenv(name, raising=False)

    @contextmanager
    def connect(agent=None, speech=None):
        with TestClient(app) as client:
            if agent is not None:
                app.state.assistant = agent
            if speech is not None:
                app.state.sarvam = speech
            yield client

    return connect


def send_turn(socket, message_type, **message):
    socket.send_json({"type": message_type, **message})
    events = []
    while True:
        reply = socket.receive_json()
        events.append(reply)
        if reply == {"type": "thinking", "on": False}:
            return events


@pytest.fixture(scope="session")
def live_server():
    pytest.importorskip("playwright.async_api")
    import uvicorn

    from app.main import app

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", int(os.getenv("UDYAM_TEST_PORT", "0"))))
        port = probe.getsockname()[1]
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(5)
