"""Phase D: hands-free mode over a fake Sarvam realtime socket (no network, no keys)."""

import asyncio
import json
import logging
from types import SimpleNamespace

from app.agent import Agent
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn
from tests.test_streaming import SlowResponses, kinds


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

    async def realtime(self, params):
        self.params = params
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
        for _ in range(3):
            socket.send_json({"type": "live_audio", "b64": FRAME})
        send_turn(socket, "secure_value", kind="aadhaar", value="234123412346")
        socket.send_json({"type": "live_audio", "b64": FRAME})
        socket.send_json({"type": "live_stop"})
        assert socket.receive_json() == {"type": "live_state", "on": False, "reason": "stopped"}
    sent = [event["event"] for event in speech.conns[0].sent]
    assert sent == ["audio_input", "end"]


def test_closing_the_secure_box_resumes_listening(ws_client):
    speech = LiveSpeech({})
    agent, _ = make_agent(calls(function_call("ask_secure", kind="pan", prompt="PAN")), say("PAN box mein."))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        socket.receive_json()
        send_turn(socket, "user_text", text="aage")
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


def test_realtime_params_use_the_requested_language_and_known_names():
    from app.live import realtime_params

    params = realtime_params("ta", ["Sunita Catering"])
    assert params["language_code"] == "ta-IN"
    assert json.loads(params["keyterms"]) == ["Sunita Catering"]
    assert "keyterms" not in realtime_params(None, [])


def test_realtime_socket_speaks_sarvams_protocol(monkeypatch):
    """The real client against a local stand-in server: URL, key header, and JSON frames."""
    from websockets.asyncio.server import serve

    from app import live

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
