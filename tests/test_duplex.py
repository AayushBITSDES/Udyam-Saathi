"""Sarvam duplex hands-free mode (app/duplex.py): streamed PCM, backchannels, barge-in, heard-only history."""

import asyncio
import json

import pytest

from app.duplex import heard_text, is_backchannel, looks_unfinished
from tests.conftest import make_agent, say
from tests.test_speech import FRAME, LiveSpeech, final, partial, speech_start, turn_done, until

SECONDS = 24000 * 2  # Bytes of PCM per second at 24 kHz.


class DuplexSpeech(LiveSpeech):
    """LiveSpeech that streams PCM like Sarvam's TTS stream: two chunks per sentence."""

    def __init__(self, script, seconds=3.0):
        super().__init__(script)
        self.seconds = seconds
        self.spoken = []

    async def tts_pcm(self, text, lang):
        self.spoken.append(text)
        half = int(self.seconds * SECONDS / 2) & ~1
        yield b"\1\0" * (half // 2)
        yield b"\1\0" * (half // 2)


@pytest.mark.parametrize("text,expected", [
    ("haan", True), ("हम्म।", True), ("हम्", True), ("hmmm", True), ("हूँ", True), ("accha ok", True), ("हाँ जी", True), ("ஆமா", True),
    ("ruko", False), ("haan lekin naam galat hai", False), ("", False), ("नहीं", False),
])
def test_backchannels(text, expected):
    assert is_backchannel(text) is expected


@pytest.mark.parametrize("text,expected", [
    ("मेरा बिज़नेस...", True), ("mera naam Sunita aur", True), ("मेरा पिन है चार दो एक", True),
    ("मेरा नाम सुनीता है।", False), ("kapde silne ka kaam hai", False), ("", False),
])
def test_unfinished_utterances(text, expected):
    assert looks_unfinished(text) is expected


def test_heard_text_keeps_whole_sentences_and_cuts_the_one_playing():
    spoken = [("पहला वाक्य पूरा है।", 1000), ("दूसरा वाक्य आधा सुना गया था यहाँ।", 2000)]
    assert heard_text(spoken, 500) == "पहला वाक्य …"
    assert heard_text(spoken, 1000) == "पहला वाक्य पूरा है।"
    assert heard_text(spoken, 2000) == "पहला वाक्य पूरा है। दूसरा वाक्य आधा …"
    assert heard_text(spoken, 9000) == "पहला वाक्य पूरा है। दूसरा वाक्य आधा सुना गया था यहाँ।"


def start_live(socket):
    hello = socket.receive_json()
    socket.send_json({"type": "live_start"})
    assert socket.receive_json() == {"type": "live_state", "on": True}
    return hello


def frames(socket, n):
    for _ in range(n):
        socket.send_json({"type": "live_audio", "b64": FRAME})


def test_a_duplex_reply_streams_pcm_and_says_it_plays_live(ws_client):
    speech = DuplexSpeech({1: [speech_start(), partial("namaste")], 2: [final("namaste, mujhe udyam karna hai")]})
    agent, _ = make_agent(say("नमस्ते! आपका काम क्या है, थोड़ा बताइए?"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        start_live(socket)
        frames(socket, 2)
        events = until(socket, lambda e: e["type"] == "live_out_done")
    audio = [e for e in events if e["type"] == "live_out_audio"]
    assert [e["seq"] for e in audio] == [0, 1] and {e["rate"] for e in audio} == {24000}
    assert next(e for e in events if e["type"] == "assistant")["audio"] == "live"
    assert "audio_chunk" not in [e["type"] for e in events] and speech.params["silence_duration_ms"] == 600


def test_config_says_duplex(ws_client, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    with ws_client() as client:
        config = client.get("/api/config").json()
    assert config["live_duplex"] is True and config["live_engine"] == "sarvam"


def run_reply_then(socket):
    """Drive one spoken turn whose reply is audible for a few seconds, then return the session events."""
    start_live(socket)
    frames(socket, 2)
    return until(socket, lambda e: e["type"] == "live_out_done")


def test_a_backchannel_over_the_reply_only_ducks_it_and_starts_no_turn(ws_client):
    speech = DuplexSpeech({
        1: [speech_start(), partial("namaste")], 2: [final("namaste ji, udyam ke baare mein batao")],
        3: [speech_start(), partial("hmm")], 4: [final("हम्म।")],
    }, seconds=6.0)
    agent, responses = make_agent(say("उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।"), say("दूसरा जवाब।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        run_reply_then(socket)
        frames(socket, 2)
        events = until(socket, lambda e: e.get("type") == "live_partial" and e.get("done"))
    kinds = [e["type"] for e in events]
    assert "live_out_clear" not in kinds and "transcript" not in kinds
    assert {"type": "live_out_duck", "id": events[kinds.index("live_out_duck")]["id"], "on": False} in events
    assert len(responses.calls) == 1


def test_a_real_interruption_clears_the_reply_and_runs_a_turn(ws_client):
    speech = DuplexSpeech({
        1: [speech_start(), partial("namaste")], 2: [final("namaste ji, udyam ke baare mein batao")],
        3: [speech_start(), partial("ruko ek minute")], 4: [final("ruko ek minute, fees kitni hai?")],
    }, seconds=6.0)
    agent, responses = make_agent(say("उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।"), say("कोई फ़ीस नहीं है।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        first = run_reply_then(socket)
        reply_id = next(e for e in first if e["type"] == "live_out_audio")["id"]
        frames(socket, 1)
        cut = until(socket, lambda e: e["type"] == "live_out_clear")
        assert cut[-1] == {"type": "live_out_clear", "id": reply_id}
        socket.send_json({"type": "live_played", "id": reply_id, "ms": 1500})
        frames(socket, 1)
        second = until(socket, lambda e: e["type"] == "live_out_done")
    assert next(e for e in second if e["type"] == "transcript")["text"] == "ruko ek minute, fees kitni hai?"
    # History keeps only what was heard of the cut reply (1.5 s of 6 s).
    history = responses.calls[1]["input"]
    said = [m["content"] for m in history if m.get("role") == "assistant"]
    assert said and said[0].endswith("…") and len(said[0]) < len("उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।")


def test_an_unfinished_utterance_waits_for_the_rest_and_merges(ws_client):
    speech = DuplexSpeech({
        1: [speech_start(), partial("mera business")], 2: [final("mera business aur")],
        3: [speech_start(), partial("kapde")], 4: [final("kapde silne ka hai")],
    })
    agent, responses = make_agent(say("बढ़िया, सिलाई का काम।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        start_live(socket)
        frames(socket, 4)
        events = until(socket, turn_done)
    assert next(e for e in events if e["type"] == "transcript")["text"] == "mera business aur kapde silne ka hai"
    assert len(responses.calls) == 1


def test_a_slow_answer_gets_a_short_acknowledgement_first(ws_client, monkeypatch):
    import asyncio

    import app.duplex as duplex

    monkeypatch.setenv("LIVE_DUPLEX_ACK", "1")
    monkeypatch.setattr(duplex, "ACK_AFTER_S", 0.05)
    monkeypatch.setattr(duplex, "ACK_CACHE", {})
    speech = DuplexSpeech({1: [speech_start(), partial("namaste")], 2: [final("namaste, udyam karna hai")]}, seconds=0.5)
    agent, responses = make_agent(say("नमस्ते! बताइए।"))
    create = responses.create

    async def slow(**kwargs):
        await asyncio.sleep(0.4)
        return await create(**kwargs)

    responses.create = slow
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        start_live(socket)
        frames(socket, 2)
        events = until(socket, lambda e: e["type"] == "live_out_done" and not e["id"].startswith("ack-"))
    audio_ids = [e["id"] for e in events if e["type"] == "live_out_audio"]
    assert audio_ids[0].startswith("ack-") and not audio_ids[-1].startswith("ack-")
    assert speech.spoken[0] in {text for options in duplex.ACKS.values() for text in options}


def test_pcm_chunks_streams_linear16_from_the_real_sarvam_client():
    import httpx

    from app.duplex import PCM_RATE, pcm_chunks
    from app.sarvam import SarvamClient

    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=b"\x01\x02\x03\x04\x05")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return [chunk async for chunk in pcm_chunks(SarvamClient("fixture-key", http), "नमस्ते", "hi")]

    chunks = asyncio.run(run())
    assert sent[0]["output_audio_codec"] == "linear16"
    assert sent[0]["speech_sample_rate"] == PCM_RATE
    assert b"".join(chunks) == b"\x01\x02\x03\x04"  # whole 16-bit samples only


def test_cancel_before_pcm_producers_start_does_not_wedge_drain(ws_client):
    from app.session import Session
    from app.speech import Voice

    events = []

    async def send(event):
        events.append(event)

    async def run():
        session = Session()
        session.duplex = True
        speech = DuplexSpeech({})
        voice = Voice(send, session, speech, live=True)
        reply = voice.reply()
        # Start the reply, queue sentences, and cancel before the PCM producer tasks run.
        await reply.start()
        reply._speak("पहला वाक्य।")
        reply._speak("दूसरा वाक्य।")
        reply.cancel()
        await reply.finish()
        await asyncio.wait_for(voice.drain(), timeout=1.0)

    asyncio.run(run())
    assert any(e["type"] == "live_out_done" for e in events)


def test_empty_and_deduped_finals_restore_ducking(ws_client):
    speech = DuplexSpeech({
        1: [speech_start(), partial("namaste")], 2: [final("namaste ji, udyam ke baare mein batao")],
        3: [speech_start(), partial("hmm")], 4: [final("हम्म।")],
        5: [speech_start(), partial("hmm")], 6: [final("हम्म।")],
        7: [speech_start()], 8: [final("")],
    }, seconds=6.0)
    agent, responses = make_agent(say("उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        run_reply_then(socket)
        frames(socket, 2)
        first_hmm = until(socket, lambda e: e.get("type") == "live_partial" and e.get("done"))
        frames(socket, 2)
        second_hmm = until(socket, lambda e: e.get("type") == "live_partial" and e.get("done"))
        frames(socket, 2)
        empty = until(socket, lambda e: e.get("type") == "live_partial" and e.get("done"))
    ducks = [e["on"] for e in (first_hmm + second_hmm + empty) if e["type"] == "live_out_duck"]
    assert ducks == [True, False, True, False, True, False]
    assert len(responses.calls) == 1


def test_final_only_interruption_waits_for_live_played_before_next_model_call(ws_client):
    speech = DuplexSpeech({
        1: [speech_start(), partial("namaste")], 2: [final("namaste ji, udyam ke baare mein batao")],
        3: [speech_start()], 4: [final("ruko, fees kitni hai?")],
    }, seconds=6.0)
    agent, responses = make_agent(say("उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।"), say("कोई फ़ीस नहीं है।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        first = run_reply_then(socket)
        reply_id = next(e for e in first if e["type"] == "live_out_audio")["id"]
        frames(socket, 2)
        cut = until(socket, lambda e: e["type"] == "live_out_clear")
        assert cut[-1] == {"type": "live_out_clear", "id": reply_id}
        socket.send_json({"type": "live_played", "id": reply_id, "ms": 1500})
        second = until(socket, lambda e: e["type"] == "live_out_done")
    assert next(e for e in second if e["type"] == "transcript")["text"] == "ruko, fees kitni hai?"
    history = responses.calls[1]["input"]
    said = [m["content"] for m in history if m.get("role") == "assistant"]
    assert said and said[0].endswith("…") and len(said[0]) < len("उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।")


def test_final_only_interruption_without_live_played_and_zero_ms_history(ws_client, monkeypatch):
    import app.duplex as duplex
    from app.session import Session
    from app.speech import Voice

    session = Session()
    reply = Voice(lambda _e: asyncio.sleep(0), session, DuplexSpeech({}), live=True).reply()
    reply.spoken = [("पहला वाक्य।", 1000), ("दूसरा वाक्य।", 1000)]
    reply.heard_ms = 0
    assert reply.history_text("पहला वाक्य। दूसरा वाक्य।") == ""

    monkeypatch.setattr(duplex, "PLAYED_WAIT_S", 0.02)
    speech = DuplexSpeech({
        1: [speech_start(), partial("namaste")], 2: [final("namaste ji, udyam ke baare mein batao")],
        3: [speech_start()], 4: [final("ruko, fees kitni hai?")],
    }, seconds=6.0)
    full = "उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।"
    agent, responses = make_agent(say(full), say("कोई फ़ीस नहीं है।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        run_reply_then(socket)
        frames(socket, 2)
        until(socket, lambda e: e["type"] == "live_out_done")
    history = responses.calls[1]["input"]
    said = [m["content"] for m in history if m.get("role") == "assistant"]
    assert said == []


def test_late_playback_receipt_for_reply_b_does_not_delete_identical_reply_a(ws_client, monkeypatch):
    import time
    import app.duplex as duplex

    monkeypatch.setenv("LIVE_DUPLEX_ACK", "0")
    monkeypatch.setattr(duplex, "PLAYED_WAIT_S", 0.02)
    identical = "उद्यम रजिस्ट्रेशन मुफ़्त है और ऑनलाइन होता है।"

    class SequencedSpeech(DuplexSpeech):
        def __init__(self, script):
            super().__init__(script, seconds=0.02)
            self.calls = 0

        async def tts_pcm(self, text, lang):
            self.calls += 1
            self.seconds = 0.02 if self.calls == 1 else 6.0
            async for chunk in super().tts_pcm(text, lang):
                yield chunk

    speech = SequencedSpeech({
        1: [speech_start(), partial("sawal ek")], 2: [final("sawal ek")],
        3: [speech_start(), partial("sawal do")], 4: [final("sawal do")],
        5: [speech_start()], 6: [final("ruko, ek aur baat")],
    })
    agent, responses = make_agent(say(identical), say(identical), say("तीसरा जवाब।"), say("चौथा जवाब।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        run_reply_then(socket)  # Turn 1 -> Reply A (0.02 s, fully heard)
        time.sleep(0.05)
        frames(socket, 2)
        second = until(socket, lambda e: e["type"] == "live_out_done")  # Turn 2 -> Reply B (6 s, audible)
        reply_b = next(e for e in second if e["type"] == "live_out_audio")["id"]
        frames(socket, 2)
        until(socket, lambda e: e["type"] == "live_out_done")  # Final-only barge-in -> timeout omits B -> Turn 3
        # Late 0 ms receipt for Reply B arrives after timeout; must not touch identical Reply A.
        socket.send_json({"type": "live_played", "id": reply_b, "ms": 0})
        socket.send_json({"type": "user_text", "text": "aage batao"})
        until(socket, lambda e: e["type"] == "live_out_done")
    history = responses.calls[3]["input"]
    said = [m["content"] for m in history if m.get("role") == "assistant"]
    assert said == [identical, "तीसरा जवाब।"]


def test_zero_ms_receipt_while_first_sentence_still_streaming_omits_reply(ws_client, monkeypatch):
    _run_stalled_first_sentence_receipt(ws_client, monkeypatch, ms=0)


def test_positive_receipt_while_first_sentence_still_streaming_omits_incomplete_sentence(ws_client, monkeypatch):
    _run_stalled_first_sentence_receipt(ws_client, monkeypatch, ms=200)


def _run_stalled_first_sentence_receipt(ws_client, monkeypatch, *, ms: int):
    monkeypatch.setenv("LIVE_DUPLEX_ACK", "0")
    gate = asyncio.Event()

    class StallingSpeech(DuplexSpeech):
        async def tts_pcm(self, text, lang):
            yield b"\1\0" * 4800  # 200 ms at 24 kHz, then stall before synthesis finishes.
            await gate.wait()

    speech = StallingSpeech({
        1: [speech_start(), partial("namaste")], 2: [final("namaste ji")],
    })
    unheard = "पहला वाक्य जो अभी पूरा स्ट्रीम भी नहीं हुआ।"
    agent, responses = make_agent(say(unheard), say("दूसरा जवाब।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        start_live(socket)
        frames(socket, 2)
        first_chunk = until(socket, lambda e: e["type"] == "live_out_audio")
        reply_id = next(e for e in first_chunk if e["type"] == "live_out_audio")["id"]
        # Browser stop-before-send order while the first TTS sentence is still streaming.
        socket.send_json({"type": "live_played", "id": reply_id, "ms": ms})
        socket.send_json({"type": "user_text", "text": "ruko, dusra sawal"})
        gate.set()
        until(socket, lambda e: e["type"] == "assistant" and e["text"] == "दूसरा जवाब।")
    history = responses.calls[1]["input"]
    said = [m["content"] for m in history if m.get("role") == "assistant"]
    assert said == []


@pytest.mark.parametrize("ms,expected", [
    (1000, []),
    (1500, ["दूसरा वाक्य …"]),
])
def test_failed_first_sentence_still_counts_its_audio_duration(ws_client, monkeypatch, ms, expected):
    import httpx

    monkeypatch.setenv("LIVE_DUPLEX_ACK", "0")

    class FirstFailsSpeech(DuplexSpeech):
        def __init__(self, script):
            super().__init__(script, seconds=1.0)

        async def tts_pcm(self, text, lang):
            yield b"\1\0" * 24000  # 1,000 ms at 24 kHz
            if "पहला वाक्य" in text:
                raise httpx.ConnectError("mid-sentence failure")

    speech = FirstFailsSpeech({
        1: [speech_start(), partial("namaste")], 2: [final("namaste ji")],
    })
    agent, responses = make_agent(
        say("पहला वाक्य अधूरा रह गया। दूसरा वाक्य दो तीन चार।"),
        say("तीसरा जवाब।"),
    )
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        first = run_reply_then(socket)
        reply_id = next(e for e in first if e["type"] == "live_out_audio")["id"]
        socket.send_json({"type": "live_played", "id": reply_id, "ms": ms})
        socket.send_json({"type": "user_text", "text": "aage"})
        until(socket, lambda e: e["type"] == "assistant" and e["text"] == "तीसरा जवाब।")
    history = responses.calls[1]["input"]
    said = [m["content"] for m in history if m.get("role") == "assistant"]
    assert said == expected
