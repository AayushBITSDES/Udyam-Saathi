"""The response-time readout: each model turn's `ai_stats` carries milliseconds to the first text, the first audio
and (for a recording) speech-to-text, measured whether or not DEBUG_TIMING logs them, and never content."""

import asyncio
import logging

from tests.conftest import ScriptedSpeech, make_agent, say, send_turn

REPLY = "Namaste ji! Aapka business kya hai? Thoda batayiye, phir form shuru karte hain."


class Speech(ScriptedSpeech):
    def __init__(self, stt_delay=0.0, tts_delay=0.0):
        super().__init__(text="mera naam Sunita hai")
        self.stt_delay, self.tts_delay = stt_delay, tts_delay

    async def stt(self, audio, mime, lang=None, *, keyterms=()):
        await asyncio.sleep(self.stt_delay)
        return await super().stt(audio, mime, lang, keyterms=keyterms)

    async def tts(self, text, lang, codec="mp3"):
        await asyncio.sleep(self.tts_delay)
        return b"clip"


def stats(events):
    found = [event for event in events if event["type"] == "ai_stats"]
    assert len(found) == 1
    return found[0]


def test_a_spoken_reply_reports_first_words_and_first_audio(ws_client, monkeypatch, caplog):
    monkeypatch.delenv("DEBUG_TIMING", raising=False)
    agent, _ = make_agent(say(REPLY))
    with caplog.at_level(logging.INFO), ws_client(agent, Speech(tts_delay=0.05)) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
    event = stats(events)
    assert set(event) == {"type", "provider", "model", "first_text_ms", "first_audio_ms"}
    assert 0 <= event["first_text_ms"] <= event["first_audio_ms"] and event["first_audio_ms"] >= 50
    # Sent once the audio is out, after the reply's last event.
    order = [e["type"] for e in events]
    assert order.index("audio_end") < order.index("ai_stats")
    assert "timing" not in caplog.text  # Measured for the panel; logged only with DEBUG_TIMING=1.


def test_a_recording_also_reports_speech_to_text(ws_client):
    agent, _ = make_agent(say(REPLY))
    with ws_client(agent, Speech(stt_delay=0.08)) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "audio", b64="AAAA", mime="audio/webm")
    event = stats(events)
    assert event["stt_ms"] >= 80 and "first_audio_ms" in event


def test_without_sarvam_voice_there_is_no_audio_time(ws_client):
    agent, _ = make_agent(say(REPLY))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
    event = stats(events)
    assert "first_text_ms" in event and "first_audio_ms" not in event and "stt_ms" not in event


def test_no_key_turns_send_no_readout(ws_client):
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
    assert "ai_stats" not in [event["type"] for event in events]


def test_the_readout_holds_numbers_only(ws_client):
    agent, _ = make_agent(say(REPLY))
    with ws_client(agent, Speech()) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        event = stats(send_turn(socket, "audio", b64="AAAA", mime="audio/webm"))
    assert all(isinstance(event[key], int) for key in event if key.endswith("_ms"))
    assert "Sunita" not in str(event) and "Namaste" not in str(event)
