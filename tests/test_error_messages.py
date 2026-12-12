"""Error messages must name the operation that failed, not a component that was not involved.

Synthetic failures only: fake model/speech clients raise generic provider or data errors carrying a
marker string, and the owner-facing error (and the log) must neither blame the wrong component nor
repeat that marker.
"""

import base64
from types import SimpleNamespace

import httpx
import pytest
from openai import APIConnectionError

from app import tools
from app.agent import Agent
from app.sarvam import SarvamError
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

MARKER = "private-provider-marker-4177"


class FailingSpeech(ScriptedSpeech):
    """Speech fake whose STT or OCR raises a chosen synthetic failure."""

    def __init__(self, error):
        super().__init__()
        self.error = error

    async def stt(self, audio, mime, lang=None, *, keyterms=()):
        raise self.error

    async def ocr(self, image, mime, kind):
        raise self.error


def connect_error():
    return httpx.ConnectError(MARKER, request=httpx.Request("POST", "https://example.invalid/stt"))


def error_after(socket, message_type, **message):
    """Send one turn, then read the error that follows the thinking-off event."""
    send_turn(socket, message_type, **message)
    return socket.receive_json()


def test_typed_turn_data_failure_is_not_blamed_on_sarvam(ws_client, monkeypatch, caplog):
    """A PIN lookup data failure on a typed turn: Sarvam speech is not involved at all."""
    agent, _ = make_agent(
        calls(function_call("find_pin", locality="Kalyan", city="", district="", state="")),
        say("Fallback reply."),
    )

    async def failed_lookup(**kwargs):
        raise OSError(MARKER)

    monkeypatch.setattr(tools, "pin_lookup", failed_lookup)
    with caplog.at_level("INFO"), ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        error = error_after(socket, "user_text", text="What is the PIN for Kalyan?", id="pin-1")
    assert error == {"type": "error", "message": "That didn't go through. Please try again.", "id": "pin-1"}
    assert "Sarvam" not in error["message"] and MARKER not in error["message"]
    assert "turn_failed OSError" in caplog.text
    assert MARKER not in caplog.text and "sarvam_failed" not in caplog.text


@pytest.mark.parametrize("error", [connect_error(), TimeoutError(MARKER)])
def test_voice_message_failure_names_transcription(ws_client, error):
    audio = base64.b64encode(b"voice").decode()
    with ws_client(speech=FailingSpeech(error)) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        message = error_after(socket, "audio", b64=audio, mime="audio/webm", id="voice-1")
    assert message == {
        "type": "error",
        "message": "That voice message couldn't be transcribed. Please try again, or type your message.",
        "id": "voice-1",
    }
    assert "Sarvam" not in message["message"] and MARKER not in message["message"]


@pytest.mark.parametrize("error", [connect_error(), TimeoutError(MARKER), ValueError(MARKER)])
def test_photo_failure_names_the_photo(ws_client, error):
    photo = base64.b64encode(b"photo").decode()
    with ws_client(speech=FailingSpeech(error)) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        message = error_after(socket, "document", kind="aadhaar", b64=photo, mime="image/png", id="doc-1")
    assert message == {
        "type": "error",
        "message": "That photo couldn't be read. Try another photo or use the secure box for private numbers.",
        "id": "doc-1",
    }
    assert "Sarvam" not in message["message"] and MARKER not in message["message"]


def test_photo_sarvam_error_keeps_its_specific_message(ws_client):
    """Authored document-reading messages (e.g. an unreadable photo format) reach the owner unchanged."""
    photo = base64.b64encode(b"photo").decode()
    speech = FailingSpeech(SarvamError("Use a JPEG or PNG photo of the selected document."))
    with ws_client(speech=speech) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        message = error_after(socket, "document", kind="aadhaar", b64=photo, mime="image/png", id="doc-2")
    assert message["message"] == "Use a JPEG or PNG photo of the selected document."


def test_unknown_secure_kind_is_not_blamed_on_the_value(ws_client):
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        message = error_after(socket, "secure_value", kind="otp", value="123456", id="sec-1")
    assert message == {
        "type": "error",
        "message": "Choose Aadhaar, PAN or bank account.",
        "id": "sec-1",
    }
    assert "123456" not in message["message"]


def test_model_provider_failure_still_names_the_reply(ws_client, caplog):
    """The correctly attributed bucket stays: a model provider connection failure is the AI's reply."""

    class FailingResponses:
        async def create(self, **kwargs):
            raise APIConnectionError(request=None, message=MARKER)

    agent = Agent(SimpleNamespace(responses=FailingResponses()))
    with caplog.at_level("INFO"), ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        message = error_after(socket, "user_text", text="namaste", id="ai-1")
    assert message == {"type": "error", "message": "The AI couldn't reply. Please try again.", "id": "ai-1"}
    assert "ai_failed" in caplog.text and MARKER not in caplog.text and MARKER not in message["message"]
