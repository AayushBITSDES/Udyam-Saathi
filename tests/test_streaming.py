"""Phase B: streamed text, sentence-by-sentence audio, masking in deltas, and barge-in."""

import asyncio
import logging
from types import SimpleNamespace

import pytest

from app.stream import split_sentences
from tests.conftest import FakeStream, ScriptedSpeech, make_agent, say, send_turn, stream_events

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


class Voice(ScriptedSpeech):
    def __init__(self, delay=0.0):
        super().__init__()
        self.spoken = []
        self.delay = delay

    async def tts(self, text, lang):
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


def test_a_secure_value_split_across_deltas_never_reaches_the_screen(ws_client):
    aadhaar = "234123412346"
    agent, _ = make_agent(say("मिल गया।"), say("मैंने नंबर 2341 2341 2346 देखा, इसे chat में मत लिखिए। अब आगे बढ़ते हैं।"))
    speech = Voice()
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value=aadhaar)
        events = send_turn(socket, "user_text", text="ok")
    deltas = [e["text"] for e in events if e["type"] == "assistant_delta"]
    assert len(deltas) > 1
    shown = "".join(deltas)
    final = next(e for e in events if e["type"] == "assistant")["text"]
    for text in (shown, final, " ".join(t for t, _ in speech.spoken)):
        assert "2341" not in text and "2346" not in text and "HIDDEN" in text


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
