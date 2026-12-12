"""Spoken replies and hands-free mode: streamed text and per-sentence TTS, the realtime speech-to-text relay,
barge-in, and what pauses the mic."""

import asyncio
import json
import logging
from types import SimpleNamespace

import pytest
from hypothesis import example, given, settings, strategies as st

from app.agent import Agent
from app.sarvam import TTS_MAX_CHARS
from app.session import Session
from app.speech import Listener, split_sentences
from tests.conftest import (
    FakeStream,
    ScriptedSpeech,
    calls,
    function_call,
    make_agent,
    say,
    send_turn,
    stream_events,
)

# ------------------------------------------------------------------------------------------------------------
# Phase B: streamed text, sentence-by-sentence audio, masking in deltas, and barge-in.

REPLY = "अच्छा, tiffin service! बढ़िया। बस दस मिनट लगेंगे, Aadhaar और PAN पास रख लीजिए। पहले Aadhaar?"


@pytest.mark.parametrize(("text", "final", "sentences", "rest"), [
    ("नमस्ते Aayush! आपका business क्या है? ", False, ["नमस्ते Aayush! आपका business क्या है?"], ""),
    ("मैं secure box खोल रहा हूँ। नंबर वहीं डालिए।", True, ["मैं secure box खोल रहा हूँ।", "नंबर वहीं डालिए।"], ""),
    ("Investment is about 1.5 lakh rupees. Next", False, ["Investment is about 1.5 lakh rupees."], "Next"),
    ("The turnover was ₹1,50,000.00 last year. Good", False, ["The turnover was ₹1,50,000.00 last year."], "Good"),
    ("Your total comes to 1.", False, [], "Your total comes to 1."),
    ("Dr. Sharma runs the shop on Station Rd. in Kalyan. Okay", False,
     ["Dr. Sharma runs the shop on Station Rd. in Kalyan."], "Okay"),
    ("A. K. Sharma is the owner of this shop. ", False, ["A. K. Sharma is the owner of this shop."], ""),
    ("Hi! Ok? Let me open the secure box now.", True, ["Hi! Ok? Let me open the secure box now."], ""),
    ("Line one is long enough here\nline two", True, ["Line one is long enough here", "line two"], ""),
])
def test_sentence_splitter(text, final, sentences, rest):
    assert split_sentences(text, final=final) == (sentences, rest)


@settings(max_examples=100, deadline=None)
@example(["Dr. Rao paid ₹1,50,000.00.", "A. K. Sharma saw 1.5 kg!"], [1, 2, 3], 1)
@example(["Dr. Rao went to Kalyan.", "Rs. 500 only."], [1, 2], 5)
@given(
    pieces=st.lists(
        st.sampled_from([
            "Dr. Rao went to Kalyan.",
            "Price is ₹1,50,000.00 today.",
            "Growth is 1.5 percent!",
            "Ask Mr. A. K. Verma?",
            "यह सही है।",
            "Rs. 500 only.",
        ]),
        min_size=1,
        max_size=4,
    ),
    cut_seed=st.lists(st.integers(1, 8), min_size=1, max_size=20),
    min_chars=st.sampled_from([1, 5, 15, 30]),
)
def test_split_sentences_streamed_at_arbitrary_cuts_preserves_text_and_abbreviations(pieces, cut_seed, min_chars):
    full = " ".join(pieces)
    emitted, buf, pos, idx = [], "", 0, 0
    while pos < len(full):
        step = cut_seed[idx % len(cut_seed)]
        idx += 1
        buf += full[pos:pos + step]
        pos += step
        done, buf = split_sentences(buf, final=False, min_chars=min_chars)
        emitted.extend(done)
    done, buf = split_sentences(buf, final=True, min_chars=min_chars)
    emitted.extend(done)
    assert buf == ""
    if min_chars == 1:
        assert emitted == pieces  # No piece is split at Dr., Mr., Rs., A. K., 1.5, or ₹1,50,000.00.
    else:
        # Every emitted chunk must end on a real sentence boundary, never inside a piece.
        piece_i = 0
        for chunk in emitted:
            acc = pieces[piece_i]
            piece_i += 1
            while len(acc) < len(chunk) and piece_i < len(pieces):
                acc = f"{acc} {pieces[piece_i]}"
                piece_i += 1
            assert chunk == acc
        assert piece_i == len(pieces)


@pytest.mark.parametrize("sentence", [
    " ".join(["उद्यम"] * 900) + "।",  # Words: cut at spaces.
    "क" * (TTS_MAX_CHARS * 2 + 7),  # No space at all: cut at the limit.
    "short sentence.",
])
def test_a_long_sentence_is_spoken_whole_in_request_sized_pieces(sentence):
    sentences, rest = split_sentences(sentence, final=True)
    assert rest == ""
    assert all(0 < len(piece) <= TTS_MAX_CHARS for piece in sentences)
    joiner = " " if " " in sentence else ""
    assert joiner.join(sentences) == sentence  # Nothing dropped, nothing repeated.


class Voice(ScriptedSpeech):
    def __init__(self, delay=0.0):
        super().__init__()
        self.spoken = []
        self.delay = delay

    async def tts(self, text, lang, codec="mp3"):
        self.spoken.append((text, lang))
        if self.delay:
            await asyncio.sleep(self.delay)
        return f"mp3:{len(self.spoken)}".encode()


def kinds(events):
    return [event["type"] for event in events]


def test_streamed_reply_event_order_and_sentence_audio(ws_client):
    speech = Voice()
    agent, responses = make_agent(say(REPLY))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="Main ghar se tiffin service chalata hoon")
    assert responses.calls[0]["stream"] is True
    order = kinds(events)
    start, final, end = order.index("assistant_start"), order.index("assistant"), order.index("audio_end")
    deltas = [e for e in events if e["type"] == "assistant_delta"]
    chunks = [e for e in events if e["type"] == "audio_chunk"]
    assert start < order.index("assistant_delta") < final < end
    assert len(deltas) > 3 and "".join(d["text"] for d in deltas).strip() == REPLY
    reply = events[final]
    assert reply["text"] == REPLY and reply["audio"] == "stream" and reply["lang"] == "hi"
    assert {e["id"] for e in [*deltas, *chunks, events[start], events[end]]} == {reply["id"]}
    assert [c["seq"] for c in chunks] == list(range(len(chunks))) and all(order.index("audio_chunk") < end
                                                                          for _ in chunks)
    sentences = [text for text, _ in speech.spoken]
    assert " ".join(sentences) == REPLY and len(sentences) == len(chunks) >= 2
    assert all(len(sentence) >= 20 for sentence in sentences[:-1])
    assert {lang for _, lang in speech.spoken} == {"hi"}


def test_first_sentence_audio_goes_out_before_the_text_finishes(ws_client):
    agent, _ = make_agent(say(REPLY))
    with ws_client(agent, Voice()) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        order = kinds(send_turn(socket, "user_text", text="namaste ji"))
    assert order.index("audio_chunk") < order.index("assistant")


def test_card_follows_the_final_text(ws_client):
    from tests.conftest import calls, function_call

    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"), function_call("read_back", names=["name"])),
        say("बस यह check कर लीजिए, सही है?"),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        order = kinds(send_turn(socket, "user_text", text="Sunita Devi"))
    assert order.index("assistant_start") < order.index("assistant") < order.index("readback")
    assert "audio_chunk" not in order  # No Sarvam: the browser speaks the final text.


def test_no_key_path_keeps_one_assistant_event(ws_client):
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        order = kinds(send_turn(socket, "user_text", text="Hello"))
    assert order.count("assistant") == 1
    assert not {"assistant_start", "assistant_delta", "audio_chunk", "audio_end"} & set(order)


class SlowResponses:
    """A model that streams one word every 20 ms, long enough for the owner to cut in."""

    def __init__(self, *texts):
        self.texts = list(texts)
        self.calls, self.streams = [], []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        text = self.texts.pop(0)
        events = list(stream_events(say(text), chunk=4))
        stream = SlowStream(events)
        self.streams.append(stream)
        return stream


class SlowStream(FakeStream):
    async def __anext__(self):
        await asyncio.sleep(0.02)
        return await super().__anext__()


def test_owner_message_cuts_off_the_reply_and_its_audio(ws_client):
    from app.agent import Agent

    long_reply = "यह एक लंबा जवाब है जो बहुत देर तक चलता रहेगा। " * 6
    responses = SlowResponses(long_reply, "ठीक है, बताइए।")
    agent = Agent(SimpleNamespace(responses=responses))
    speech = Voice(delay=0.5)
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "namaste"})
        first = []
        while (event := socket.receive_json())["type"] != "assistant_delta":
            first.append(event)
        socket.send_json({"type": "user_text", "text": "ruko ek minute"})
        while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
            first.append(event)
        second = send_turn_tail(socket)
    cut = next(e for e in first if e["type"] == "assistant")
    assert len(cut["text"]) < len(long_reply.strip())
    assert responses.streams[0].closed
    assert "audio_end" in kinds(first) and "audio_chunk" not in kinds(first)
    assert next(e for e in second if e["type"] == "assistant")["text"] == "ठीक है, बताइए।"
    # The next turn sees what the owner actually heard.
    history = responses.calls[1]["input"]
    assert history[1]["role"] == "assistant" and history[1]["content"] == cut["text"]


def send_turn_tail(socket):
    events = []
    while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
        events.append(event)
    return events


def test_mic_press_interrupt_stops_audio_not_yet_sent(ws_client):
    speech = Voice(delay=0.3)
    agent, _ = make_agent(say(REPLY))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "namaste"})
        events = []
        while (event := socket.receive_json())["type"] != "assistant":
            events.append(event)
        socket.send_json({"type": "interrupt"})
        events.extend(send_turn_tail(socket))
    assert "audio_end" in kinds(events)
    assert "audio_chunk" not in kinds(events)


def test_timing_logs_hold_no_content(ws_client, monkeypatch, caplog):
    monkeypatch.setenv("DEBUG_TIMING", "1")
    agent, _ = make_agent(say(REPLY))
    with caplog.at_level(logging.INFO), ws_client(agent, Voice()) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text="mera naam Aayush hai")
    timing = [record.getMessage() for record in caplog.records if record.getMessage().startswith("timing")]
    assert any("first_text_ms=" in line for line in timing) and any("first_audio_ms=" in line for line in timing)
    assert "Aayush" not in caplog.text and "tiffin" not in caplog.text


# ------------------------------------------------------------------------------------------------------------
# Phase D: hands-free mode over a fake Sarvam realtime socket (no network, no keys).

def speech_start():
    return {"event": "vad.speech_start"}


def partial(text):
    return {"event": "transcript.partial", "text": text}


def final(text, language="hi-IN"):
    return {"event": "transcript.final", "text": text, "language": language}


class FakeRealtime:
    """Answers the Nth audio frame with scripted events, like Sarvam's VAD and transcripts would."""

    def __init__(self, script):
        self.script = script
        self.sent, self.frames = [], 0
        self.events_out: asyncio.Queue = asyncio.Queue()
        self.closed = False

    async def send(self, event):
        self.sent.append(event)
        if event["event"] == "audio_input":
            self.frames += 1
            for item in self.script.get(self.frames, []):
                self.events_out.put_nowait(item)

    async def events(self):
        while (event := await self.events_out.get()) is not None:
            yield event

    async def close(self):
        self.closed = True
        self.events_out.put_nowait(None)


class LiveSpeech(ScriptedSpeech):
    def __init__(self, script):
        super().__init__()
        self.script = script
        self.conns = []
        self.all_params = []

    async def realtime(self, params):
        self.params = params
        self.all_params.append(params)
        conn = FakeRealtime(self.script)
        self.conns.append(conn)
        return conn


FRAME = "AAAA" * 100  # 300 bytes of silence-shaped PCM, base64


def until(socket, predicate):
    events = []
    while True:
        event = socket.receive_json()
        events.append(event)
        if predicate(event):
            return events


def turn_done(event):
    return event == {"type": "thinking", "on": False}


def test_a_spoken_utterance_drives_a_whole_turn(ws_client):
    speech = LiveSpeech({
        1: [speech_start(), partial("मेरा नाम")],
        2: [partial("मेरा नाम Aayush")],
        3: [{"event": "vad.speech_end"}, final("मेरा नाम Aayush है")],
    })
    agent, responses = make_agent(say("नमस्ते Aayush! आप क्या काम करते हो?"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        hello = socket.receive_json()
        assert hello["config"]["live"] is False  # No Sarvam key in the environment.
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == {"type": "live_state", "on": True}
        for _ in range(3):
            socket.send_json({"type": "live_audio", "b64": FRAME})
        events = until(socket, turn_done)
    partials = [e for e in events if e["type"] == "live_partial"]
    assert [p["text"] for p in partials] == ["मेरा नाम", "मेरा नाम Aayush"]
    utterance = partials[0]["id"]
    assert {e["id"] for e in partials} == {utterance}
    assert {"type": "transcript", "text": "मेरा नाम Aayush है", "id": utterance} in events
    assert {"type": "live_speech", "on": True} in events and {"type": "live_speech", "on": False} in events
    assert responses.calls[0]["input"][-1]["content"] == "मेरा नाम Aayush है"
    assert next(e for e in events if e["type"] == "assistant")["lang"] == "hi"
    params = speech.params
    assert params["model"] == "saaras:v4" and params["mode"] == "codemix" and params["language_code"] == "auto"
    assert params["encoding"] == "linear16" and params["sample_rate"] == 16000
    assert [e["event"] for e in speech.conns[0].sent][:3] == ["audio_input"] * 3


def test_the_owner_talking_cuts_off_the_reply(ws_client):
    long_reply = "यह एक लंबा जवाब है जो बहुत देर तक चलता रहेगा। " * 6
    responses = SlowResponses(long_reply, "ठीक है, बताइए।")
    speech = LiveSpeech({2: [speech_start(), partial("ruko")], 3: [final("ruko ek minute")]})
    with ws_client(Agent(SimpleNamespace(responses=responses)), speech) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "namaste"})
        first = until(socket, lambda e: e["type"] == "assistant_delta")
        for _ in range(3):
            socket.send_json({"type": "live_audio", "b64": FRAME})
        first += until(socket, turn_done)
        second = until(socket, turn_done)
    cut = next(e for e in first if e["type"] == "assistant")
    assert len(cut["text"]) < len(long_reply.strip()) and responses.streams[0].closed
    order = kinds(first)
    assert order.index("live_partial") < order.index("assistant")
    assert next(e for e in second if e["type"] == "transcript")["text"] == "ruko ek minute"
    assert next(e for e in second if e["type"] == "assistant")["text"] == "ठीक है, बताइए।"


def test_no_audio_reaches_speech_to_text_while_the_secure_box_is_open(ws_client):
    speech = LiveSpeech({})
    agent, _ = make_agent(calls(function_call("ask_secure", kind="aadhaar", prompt="Aadhaar box mein daaliye")),
                          say("Aadhaar neeche box mein daaliye."), say("Mil gaya."))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        send_turn(socket, "user_text", text="aage chalo")
        # Before the owner taps the inline secure button, the mic stays live so they can ask a question.
        socket.send_json({"type": "live_audio", "b64": FRAME})
        # Once the owner opens the secure sheet, no audio reaches speech-to-text until they submit.
        socket.send_json({"type": "secure_open"})
        for _ in range(3):
            socket.send_json({"type": "live_audio", "b64": FRAME})
        send_turn(socket, "secure_value", kind="aadhaar", value="234123412346")
        socket.send_json({"type": "live_audio", "b64": FRAME})
        socket.send_json({"type": "live_stop"})
        assert socket.receive_json() == {"type": "live_state", "on": False, "reason": "stopped"}
    sent = [event["event"] for event in speech.conns[0].sent]
    assert sent == ["audio_input", "audio_input", "end"]


def test_closing_the_secure_box_resumes_listening(ws_client):
    speech = LiveSpeech({})
    agent, _ = make_agent(calls(function_call("ask_secure", kind="pan", prompt="PAN")), say("PAN box mein."))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        send_turn(socket, "user_text", text="aage")
        socket.send_json({"type": "secure_open"})
        socket.send_json({"type": "live_audio", "b64": FRAME})
        socket.send_json({"type": "secure_cancel"})
        socket.send_json({"type": "live_audio", "b64": FRAME})
        socket.send_json({"type": "live_stop"})
        socket.receive_json()
    assert [event["event"] for event in speech.conns[0].sent] == ["audio_input", "end"]


def test_a_secure_value_spoken_aloud_is_masked_in_partials(ws_client):
    speech = LiveSpeech({1: [partial("mera aadhaar 2341 2341 2346 hai")], 2: [final("")]})
    with ws_client(make_agent(say("Mil gaya."), say("ok"))[0], speech) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value="234123412346")
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        socket.send_json({"type": "live_audio", "b64": FRAME})
        shown = socket.receive_json()
        socket.send_json({"type": "live_audio", "b64": FRAME})
        dropped = socket.receive_json()
    assert shown["type"] == "live_partial" and "2341" not in shown["text"] and "HIDDEN" in shown["text"]
    assert dropped == {"type": "live_partial", "id": shown["id"], "text": "", "done": True}


def test_live_mode_falls_back_without_sarvam_or_in_demo(ws_client):
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == {"type": "live_state", "on": False, "reason": "off"}
        socket.send_json({"type": "live_audio", "b64": FRAME})  # Ignored, no error.
        events = send_turn(socket, "user_text", text="Hello")
        assert "error" not in kinds(events)

    class Broken(ScriptedSpeech):
        async def realtime(self, params):
            raise OSError("connection refused")

    with ws_client(None, Broken()) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == {"type": "live_state", "on": False, "reason": "unavailable"}


def test_a_dropped_sarvam_socket_turns_live_off_and_press_to_talk_still_works(ws_client):
    speech = LiveSpeech({1: [{"event": "error", "code": "inactivity_timeout", "is_fatal": True, "message": "x"}]})
    agent, _ = make_agent(say("Haan, boliye."))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        socket.send_json({"type": "live_audio", "b64": FRAME})
        assert socket.receive_json() == {"type": "live_state", "on": False, "reason": "ended"}
        events = send_turn(socket, "audio", b64="AAAA", mime="audio/webm")
    assert next(e for e in events if e["type"] == "transcript")["text"] == "haan sahi hai"
    assert "Haan" in next(e for e in events if e["type"] == "assistant")["text"]


def test_hands_free_logs_hold_no_transcripts(ws_client, caplog):
    speech = LiveSpeech({1: [partial("mera naam Sunita")], 2: [final("mera naam Sunita hai")]})
    agent, _ = make_agent(say("Namaste Sunita!"))
    with caplog.at_level(logging.DEBUG), ws_client(agent, speech) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        for _ in range(2):
            socket.send_json({"type": "live_audio", "b64": FRAME})
        until(socket, turn_done)
    assert "Sunita" not in caplog.text and FRAME not in caplog.text


def test_realtime_params_use_the_requested_language_and_known_names(monkeypatch):
    from app.speech import realtime_params

    monkeypatch.delenv("LIVE_SILENCE_MS", raising=False)
    params = realtime_params("ta", ["Sunita Catering"])
    assert params["language_code"] == "ta-IN"
    assert params["silence_duration_ms"] == 1200
    assert json.loads(params["keyterms"]) == ["Sunita Catering"]
    assert "keyterms" not in realtime_params(None, [])


def test_realtime_socket_speaks_sarvams_protocol(monkeypatch):
    """The real client against a local stand-in server: URL, key header, and JSON frames."""
    from websockets.asyncio.server import serve

    from app import speech as live

    seen = {}

    async def handler(conn):
        seen["path"] = conn.request.path
        seen["key"] = conn.request.headers.get("api-subscription-key")
        seen["first"] = json.loads(await conn.recv())
        await conn.send(json.dumps({"event": "transcript.final", "text": "haan ji"}))

    async def go():
        async with serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            monkeypatch.setattr(live, "REALTIME", f"ws://127.0.0.1:{port}/speech-to-text-realtime/ws")
            conn = await live.SarvamRealtime.open({"api-subscription-key": "test-key"},
                                                  live.realtime_params(None, []))
            await conn.send({"event": "audio_input", "audio": FRAME})
            got = [event async for event in conn.events()]
            await conn.close()
            return got

    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    events = asyncio.run(go())
    assert events == [{"event": "transcript.final", "text": "haan ji"}]
    assert seen["key"] == "test-key" and seen["first"] == {"event": "audio_input", "audio": FRAME}
    assert seen["path"].startswith("/speech-to-text-realtime/ws?") and "model=saaras%3Av4" in seen["path"]


def test_a_failed_stream_stops_its_audio_and_frees_the_reply(ws_client, monkeypatch):
    from app import main
    from tests.conftest import FakeStream

    speech = Voice(delay=0.05)
    agent, responses = make_agent()
    sentence = "Yeh ek poora sentence hai jo bola jayega."
    events_in = [
        SimpleNamespace(type="response.output_item.added",
                        item=SimpleNamespace(type="message", phase=None, content=[])),
        SimpleNamespace(type="response.output_text.delta", delta=sentence + " Aur yeh"),
        SimpleNamespace(type="response.failed", response=None),
    ]

    async def create(**kwargs):
        responses.calls.append(kwargs)
        return FakeStream(iter(events_in))

    monkeypatch.setattr(responses, "create", create)
    sessions = []
    real = main.Session
    monkeypatch.setattr(main, "Session", lambda **kw: sessions.append(real(**kw)) or sessions[-1])
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
        error = socket.receive_json()
    order = kinds(events)
    assert order.index("assistant_start") < order.index("audio_end") and error["type"] == "error"
    assert sessions[0].reply is None


def test_a_hands_free_yes_begun_before_a_card_appeared_does_not_confirm_it(ws_client):
    from tests.conftest import calls, function_call

    speech = LiveSpeech({1: [speech_start(), partial("हाँ")], 2: [final("हाँ")]})
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"), function_call("read_back", names=["name"])),
        say("सही है?"),
        calls(function_call("confirm_fields", names=["name"])),
        say("किस बारे में?"),
    )
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        socket.send_json({"type": "live_audio", "b64": FRAME})  # The owner starts talking: no card on screen.
        socket.send_json({"type": "user_text", "text": "Sunita Devi"})
        card = next(e for e in until(socket, turn_done) if e["type"] == "readback")["id"]
        socket.send_json({"type": "live_audio", "b64": FRAME, "card": card})  # Their "yes" ends after it appears.
        events = until(socket, turn_done)
    assert "readback_confirmed" not in kinds(events)
    assert {"type": "readback_cancelled", "id": card} in events


def test_a_hands_free_yes_confirms_the_card_that_was_showing(ws_client):
    from tests.conftest import calls, function_call

    speech = LiveSpeech({1: [speech_start(), partial("हाँ")], 2: [final("हाँ")]})
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"), function_call("read_back", names=["name"])),
        say("सही है?"),
        calls(function_call("confirm_fields", names=["name"])),
        say("बढ़िया।"),
    )
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "Sunita Devi"})
        card = next(e for e in until(socket, turn_done) if e["type"] == "readback")["id"]
        for _ in range(2):
            socket.send_json({"type": "live_audio", "b64": FRAME, "card": card})
        events = until(socket, turn_done)
    assert {"type": "readback_confirmed", "id": card} in events and "readback_cancelled" not in kinds(events)


def test_duplicate_live_final_is_dropped_but_same_yes_on_new_card_passes(ws_client):
    speech = LiveSpeech({
        1: [speech_start(), final("Hey, what's up?"), speech_start(), final("Hey what's up")],
        2: [speech_start(), final("Services")],
        3: [speech_start(), final("Services")],
        4: [speech_start(), final("Yes")],
        5: [speech_start(), final("Yes")],
    })
    agent, responses = make_agent(
        say("Hi! What work does your business do?"),
        say("Got it — services."),
        say("Noted again."),
        say("Great!"),
        say("Next!"),
    )
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        socket.send_json({"type": "live_audio", "b64": FRAME})
        until(socket, turn_done)
        socket.send_json({"type": "live_audio", "b64": FRAME})
        until(socket, turn_done)
        socket.send_json({"type": "live_audio", "b64": FRAME})
        until(socket, turn_done)
        socket.send_json({"type": "live_audio", "b64": FRAME, "card": "card-1"})
        until(socket, turn_done)
        socket.send_json({"type": "live_audio", "b64": FRAME, "card": "card-2"})
        until(socket, turn_done)
    owner_turns = [call["input"][-1]["content"] for call in responses.calls]
    assert owner_turns == ["Hey, what's up?", "Services", "Services", "Yes", "Yes"]


# ------------------------------------------------------------------------------------------------------------
# F023: the realtime connection fixes its language at connect time, so a language switch must replace it
# (when listening) and must start nothing (when idle or stopped).

class FakeConn:
    """One fake realtime socket whose events the test pushes by hand."""

    def __init__(self):
        self.sent, self.closed, self.late_on_close = [], False, None
        self.queue: asyncio.Queue = asyncio.Queue()

    async def send(self, event):
        self.sent.append(event)

    async def events(self):
        while (event := await self.queue.get()) is not None:
            yield event

    async def close(self):
        self.closed = True
        if self.late_on_close is not None:
            self.queue.put_nowait(self.late_on_close)
        self.queue.put_nowait(None)

    def push(self, event):
        self.queue.put_nowait(event)


class FakeProvider:
    def __init__(self):
        self.conns, self.params_list, self.on_connect = [], [], None

    async def realtime(self, params):
        self.params_list.append(dict(params))
        if self.on_connect is not None:
            self.on_connect(len(self.conns))
        conn = FakeConn()
        self.conns.append(conn)
        return conn


def make_listener():
    session, provider, sent, submitted = Session(), FakeProvider(), [], []

    async def send(event):
        sent.append(event)

    async def submit(message):
        submitted.append(message)

    return Listener(session, send, submit, provider), session, provider, sent, submitted


async def wait_until(predicate):
    for _ in range(100):
        if predicate():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("condition never happened")


def test_listener_reopens_with_new_language_when_active_and_not_when_unchanged():
    async def run():
        listener, session, provider, sent, submitted = make_listener()
        await listener.start()
        assert provider.params_list[0]["language_code"] == "auto"
        session.lang_lock = "hi"
        listener.language_changed()
        await listener.restart
        assert [p["language_code"] for p in provider.params_list] == ["auto", "hi-IN"]
        assert provider.conns[0].closed and {"event": "end"} in provider.conns[0].sent
        assert [e for e in sent if e["type"] == "live_state"] == [{"type": "live_state", "on": True}] * 2
        listener.language_changed()  # Unchanged: no extra start.
        await asyncio.sleep(0.02)
        assert len(provider.conns) == 2
        await listener.audio(FRAME)
        assert [e["event"] for e in provider.conns[1].sent] == ["audio_input"]
        provider.conns[1].push(final("नमस्ते"))
        await wait_until(lambda: len(submitted) == 1)
        assert submitted[0]["text"] == "नमस्ते" and submitted[0]["language_code"] == "hi-IN"
        await listener.stop()

    asyncio.run(run())


def test_language_change_while_idle_or_stopped_starts_nothing():
    async def run():
        listener, session, provider, sent, submitted = make_listener()
        session.lang_lock = "hi"
        listener.language_changed()
        await asyncio.sleep(0.02)
        assert provider.conns == [] and listener.restart is None
        await listener.start()
        assert [p["language_code"] for p in provider.params_list] == ["hi-IN"]
        await listener.stop()
        session.lang_lock = "en"
        listener.language_changed()
        await asyncio.sleep(0.02)
        assert len(provider.conns) == 1 and listener.restart is None
        await listener.start()  # Hands-free resumes only on an explicit start, in the new language.
        assert [p["language_code"] for p in provider.params_list] == ["hi-IN", "en-IN"]
        await listener.stop()

    asyncio.run(run())


def test_language_change_while_connecting_never_listens_in_old_language():
    async def run():
        listener, session, provider, sent, submitted = make_listener()

        def flip(index):
            if index == 0:
                session.lang_lock = "hi"
                listener.language_changed()  # Still starting: start() itself must not settle for `auto`.

        provider.on_connect = flip
        await listener.start()
        assert [p["language_code"] for p in provider.params_list] == ["auto", "hi-IN"]
        assert provider.conns[0].closed and provider.conns[0].sent == [{"event": "end"}]
        assert listener.opened_lang == "hi-IN"
        assert [e for e in sent if e["type"] == "live_state"] == [{"type": "live_state", "on": True}]
        await listener.audio(FRAME)
        assert provider.conns[0].sent == [{"event": "end"}]
        assert [e["event"] for e in provider.conns[1].sent] == ["audio_input"]
        await listener.stop()

    asyncio.run(run())


def test_language_change_mid_utterance_drops_old_speech_without_duplicate():
    async def run():
        listener, session, provider, sent, submitted = make_listener()
        await listener.start()
        old = provider.conns[0]
        old.late_on_close = final("पुराना जवाब")
        old.push(speech_start())
        old.push(partial("मेरा नाम"))
        await wait_until(lambda: any(e["type"] == "live_partial" and e["text"] for e in sent))
        utterance = next(e["id"] for e in sent if e["type"] == "live_partial")
        session.lang_lock = "hi"
        listener.language_changed()
        await listener.restart
        assert {"type": "live_partial", "id": utterance, "text": "", "done": True} in sent
        await asyncio.sleep(0.02)
        assert submitted == [] and old.closed  # The late final arriving during close is never read.
        new = provider.conns[1]
        await listener.audio(FRAME)
        new.push(speech_start())
        new.push(final("मेरा नाम Sunita"))
        await wait_until(lambda: len(submitted) == 1)
        new.push(final("मेरा नाम Sunita"))  # A duplicate final on the new connection is still dropped.
        await asyncio.sleep(0.02)
        assert [message["text"] for message in submitted] == ["मेरा नाम Sunita"]
        await listener.stop()

    asyncio.run(run())


def test_listening_reopens_when_owner_asks_for_a_language_and_when_picker_clears_it(ws_client):
    speech = LiveSpeech({})
    agent, _ = make_agent(say("ज़रूर, हिंदी में।"))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == {"type": "live_state", "on": True}
        send_turn(socket, "user_text", text="Can you speak to me in Hindi?")
        reopened = until(socket, lambda e: e == {"type": "live_state", "on": True})
        assert {"type": "live_state", "on": False} not in reopened
        assert [p["language_code"] for p in speech.all_params] == ["auto", "hi-IN"]
        assert speech.conns[0].closed
        socket.send_json({"type": "set_lang", "lang": "kn"})  # The picker clears the requested language.
        until(socket, lambda e: e == {"type": "live_state", "on": True})
        assert [p["language_code"] for p in speech.all_params] == ["auto", "hi-IN", "auto"]
        assert speech.conns[1].closed
        socket.send_json({"type": "live_audio", "b64": FRAME})
        socket.send_json({"type": "live_stop"})
        assert socket.receive_json() == {"type": "live_state", "on": False, "reason": "stopped"}
    assert [conn.frames for conn in speech.conns] == [0, 0, 1]


def test_spoken_language_request_reopens_listening_for_next_utterance(ws_client):
    speech = LiveSpeech({1: [speech_start(), final("English please", "en-IN")]})
    agent, responses = make_agent(say("Of course, English from now on."), say("Hello again."))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == {"type": "live_state", "on": True}
        socket.send_json({"type": "live_audio", "b64": FRAME})
        until(socket, turn_done)
        reopened = until(socket, lambda e: e == {"type": "live_state", "on": True})
        assert {"type": "live_state", "on": False} not in reopened
        assert [p["language_code"] for p in speech.all_params] == ["auto", "en-IN"]
        assert speech.conns[0].closed
        speech.conns[1].script = {1: [speech_start(), final("Hello again", "en-IN")]}
        socket.send_json({"type": "live_audio", "b64": FRAME})
        until(socket, turn_done)
    assert [call["input"][-1]["content"] for call in responses.calls] == ["English please", "Hello again"]
    assert len(speech.conns) == 2
