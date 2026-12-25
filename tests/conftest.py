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

os.environ["PIN_API"] = "0"  # PIN lookups stay on the bundled list; tests that need the online one set it.

from app.agent import Agent
from app.link import LINKS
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
        LINKS.clear()  # Phones a browser test left waiting on its own server do not count on this one.
        with TestClient(app) as client:
            if agent is not None:
                app.state.assistant = agent
            if speech is not None:
                app.state.sarvam = speech
            yield client

    return connect


def has_fill(events, name, value):
    """A dispatched fill for this name/value, carrying its per-attempt id (whose value a test cannot pin)."""
    return any(isinstance(event, dict) and event.get("type") == "portal_fill" and event.get("name") == name
               and event.get("value") == value and isinstance(event.get("fill"), str) for event in events)


def ack_fill(session, event):
    """A stand-in portal taking a fill it was sent: settle that attempt (ids only, never the value)."""
    if isinstance(event, dict) and event.get("type") == "portal_fill":
        session.apply_fill_ack(event.get("fill"), True)


def ack_portal_fill(socket, event, ok=True):
    """Stand in for the chat page and its portal taking one dispatched fill: acknowledge that attempt by its
    id alone (never the value), as web/portal.js does. Explicitly opt in per test (a raw receive loop calls
    this itself; send_turn's ack_fills does); there is no global patch, so a test whose portal stays silent
    really leaves the fill merely sent. Returns whether an acknowledgement went out."""
    if isinstance(event, dict) and event.get("type") == "portal_fill" and isinstance(event.get("fill"), str):
        socket.send_json({"type": "portal_fill_ack", "fill": event["fill"], "ok": ok is True})
        return True
    return False


def send_turn(socket, message_type, *, ack_fills=False, **message):
    socket.send_json({"type": message_type, **message})
    events = []
    while True:
        reply = socket.receive_json()
        events.append(reply)
        if ack_fills:
            ack_portal_fill(socket, reply)
        if reply == {"type": "thinking", "on": False}:
            return events


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """REQUIRE_BROWSER=1 (CI): a test that skips for want of Playwright or Chromium fails instead, so a green
    run means the real-browser tests ran."""
    report = (yield).get_result()
    if os.getenv("REQUIRE_BROWSER") == "1" and report.skipped and not hasattr(report, "wasxfail"):
        report.outcome = "failed"
        report.longrepr = f"Skipped while REQUIRE_BROWSER=1: {report.longrepr}"


@pytest.fixture(scope="session")
def live_server():
    pytest.importorskip("playwright.async_api")
    import uvicorn

    from app.main import app

    # The server gets the socket already bound, so no other process can take the port in between.
    sock = socket.socket()
    sock.bind(("127.0.0.1", int(os.getenv("UDYAM_TEST_PORT", "0"))))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not srv.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            sock.close()
            pytest.fail("The test server did not start.")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(5)
    sock.close()
