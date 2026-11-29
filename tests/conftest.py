"""Scripted model and speech fakes shared by the suite."""

import json
from contextlib import contextmanager
from itertools import count
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agent import Agent
from app.main import app

_call_seq = count()


def function_call(name, /, **args):
    return SimpleNamespace(
        type="function_call", name=name, call_id=f"call_{name}_{next(_call_seq)}",
        arguments=json.dumps(args),
    )


def say(text):
    return SimpleNamespace(output=[], output_text=text)


def calls(*tools):
    return SimpleNamespace(output=list(tools), output_text="")


class FakeResponses:
    def __init__(self, *replies):
        self.calls = []
        self.replies = list(replies)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self.replies:
            raise AssertionError("scripted model ran out of replies")
        return self.replies.pop(0)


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

    async def tts(self, text, lang):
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
