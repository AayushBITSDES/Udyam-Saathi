"""Test switches (TEST_SWITCHES=1): pulling the plug on one conversation's AI model or Sarvam voice, so the
fallback can be watched: the backup model answers, the phone's own voice reads the reply, the mic uses the
browser's recognition. Nothing changes for other conversations, or with the setting off."""

from types import SimpleNamespace

import pytest

from app.agent import Agent
from app.turns import VOICE_SWITCHED_OFF
from tests.conftest import FakeResponses, ScriptedSpeech, say, send_turn
from tests.test_failover import OPENAI, pair

REPLY = "Namaste ji! Aapka business kya hai? Thoda batayiye, phir form shuru karte hain."


class Speech(ScriptedSpeech):
    def __init__(self):
        super().__init__()
        self.spoken, self.heard_audio, self.opened = [], 0, 0

    async def stt(self, audio, mime, lang=None, *, keyterms=()):
        self.heard_audio += 1
        return await super().stt(audio, mime, lang, keyterms=keyterms)

    async def tts(self, text, lang, codec="mp3"):
        self.spoken.append(text)
        return b"clip"

    async def realtime(self, params):
        self.opened += 1
        raise OSError("not in this test")


@pytest.fixture
def switches(monkeypatch):
    monkeypatch.setenv("TEST_SWITCHES", "1")


def flip(socket, part, on):
    socket.send_json({"type": "test_switch", "part": part, "on": on})
    return socket.receive_json()


def types(events):
    return [event["type"] for event in events]


def answer(events):
    return next(event for event in events if event["type"] == "assistant")["text"]


def test_switches_are_off_unless_the_server_turns_them_on(ws_client, monkeypatch):
    monkeypatch.delenv("TEST_SWITCHES", raising=False)
    primary = FakeResponses(say(REPLY))
    with ws_client(pair(primary, FakeResponses())) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["config"]["switches"] is False
        assert flip(socket, "model", True) == {"type": "error", "message": "Test switches are off on this server."}
        events = send_turn(socket, "user_text", text="namaste")
    assert answer(events) == REPLY and len(primary.calls) == 1


def test_model_down_hands_every_turn_to_the_backup_until_it_is_off(ws_client, switches):
    primary = FakeResponses(say("Phir se OpenAI."), say(REPLY))
    backup = FakeResponses(say("Sarvam yahan hai."), say("Sarvam phir se."))
    agent = pair(primary, backup)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["config"]["switches"] is True
        assert flip(socket, "model", True) == {"type": "test_switches", "model": True, "voice": False}
        first = send_turn(socket, "user_text", text="namaste")
        second = send_turn(socket, "user_text", text="aur?")
        assert agent.backends[0].down_until == 0.0  # Only this conversation sees the model as down.
        with client.websocket_connect("/ws") as other:
            other.receive_json()
            elsewhere = send_turn(other, "user_text", text="namaste")
        assert flip(socket, "model", False)["model"] is False
        third = send_turn(socket, "user_text", text="ab?")
    assert "error" not in types(first + second + third)
    assert (answer(first), answer(second)) == ("Sarvam yahan hai.", "Sarvam phir se.")
    stats = next(event for event in first if event["type"] == "ai_stats")
    assert stats["provider"] == "sarvam" and stats["failover"] == {"from": "openai", "reason": "switch"}
    assert answer(elsewhere) == "Phir se OpenAI." and answer(third) == REPLY
    assert len(primary.calls) == 2  # The other conversation and the turn after; switched-off turns sent nothing.


def test_model_down_with_no_backup_is_the_usual_error(ws_client, switches):
    primary = FakeResponses()
    agent = Agent(SimpleNamespace(responses=primary), config=OPENAI)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        flip(socket, "model", True)
        send_turn(socket, "user_text", text="namaste", id="t1")
        error = socket.receive_json()
    assert error == {"type": "error", "message": "The AI couldn't reply. Please try again.", "id": "t1"}
    assert primary.calls == []


def test_voice_down_reads_replies_with_the_phone_and_stops_sarvam_listening(ws_client, switches):
    speech = Speech()
    agent = pair(FakeResponses(say(REPLY), say(REPLY)), FakeResponses())
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        assert flip(socket, "voice", True) == {"type": "test_switches", "model": False, "voice": True}
        events = send_turn(socket, "user_text", text="namaste")
        socket.send_json({"type": "audio", "b64": "AAAA", "mime": "audio/webm", "id": "a1"})
        refused = socket.receive_json()
        socket.send_json({"type": "live_start"})
        live = socket.receive_json()
        socket.send_json({"type": "reset"})  # New conversation keeps the switch.
        after_reset = send_turn(socket, "user_text", text="namaste")
    assert "audio_chunk" not in types(events + after_reset) and speech.spoken == []
    final = next(event for event in events if event["type"] == "assistant")
    assert final["text"] == REPLY and "audio_end" in types(events)  # No chunks: the browser speaks the text.
    assert refused == {"type": "error", "message": VOICE_SWITCHED_OFF, "id": "a1"} and speech.heard_audio == 0
    assert live == {"type": "live_state", "on": False, "reason": "unavailable"} and speech.opened == 0


def test_voice_back_on_speaks_with_sarvam_again(ws_client, switches):
    speech = Speech()
    agent = pair(FakeResponses(say(REPLY)), FakeResponses())
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        flip(socket, "voice", True)
        assert flip(socket, "voice", False) == {"type": "test_switches", "model": False, "voice": False}
        events = send_turn(socket, "user_text", text="namaste")
    assert "audio_chunk" in types(events) and speech.spoken


@pytest.mark.parametrize("message", [
    {"type": "test_switch", "part": "portal", "on": True},
    {"type": "test_switch", "part": "model", "on": "yes"},
    {"type": "test_switch", "part": "model"},
])
def test_a_malformed_switch_changes_nothing(ws_client, switches, message):
    with ws_client(pair(FakeResponses(say(REPLY)), FakeResponses())) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json(message)
        assert socket.receive_json()["type"] == "error"
        events = send_turn(socket, "user_text", text="namaste")
    assert "failover" not in next(event for event in events if event["type"] == "ai_stats")


def test_voice_down_stops_hands_free_after_telling_the_phone(ws_client, switches):
    from tests.test_speech import LiveSpeech

    speech = LiveSpeech([])
    agent = pair(FakeResponses(), FakeResponses())
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == {"type": "live_state", "on": True}
        socket.send_json({"type": "test_switch", "part": "voice", "on": True})
        first, second = socket.receive_json(), socket.receive_json()
    # The phone notes hands-free was on before it hears listening stop, so it can bring it back.
    assert first == {"type": "test_switches", "model": False, "voice": True}
    assert second == {"type": "live_state", "on": False, "reason": "stopped"}
