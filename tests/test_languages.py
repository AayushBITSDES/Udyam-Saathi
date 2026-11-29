import asyncio
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import Agent
from app.main import app, handle
from app.sarvam import SARVAM_LANGS, SARVAM_SPEAKERS, SUPPORTED_LANGS, SarvamClient, normalize_lang, sarvam_lang
from app.session import LANG_NAMES, Session, detect_lang
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn


@pytest.mark.parametrize(("code", "expected"), [
    ("en", "en-IN"),
    ("hi", "hi-IN"),
    ("kn", "kn-IN"),
    ("gu", "gu-IN"),
    ("bn", "bn-IN"),
    ("mr", "mr-IN"),
    ("te", "te-IN"),
    ("ta", "ta-IN"),
    ("pa", "pa-IN"),
    ("ml", "ml-IN"),
])
def test_supported_codes_map_to_sarvam_bcp47_and_valid_speaker(code, expected):
    assert code in SUPPORTED_LANGS
    assert SARVAM_LANGS[code] == expected
    assert sarvam_lang(code) == expected
    assert SARVAM_SPEAKERS[code]

    captured = {}

    def handle_req(request):
        if request.url.path == "/speech-to-text":
            captured["stt"] = request.content
            return httpx.Response(200, json={"transcript": "ok", "language_code": expected})
        if request.url.path == "/text-to-speech":
            captured["tts"] = json.loads(request.content)
            return httpx.Response(200, json={"audios": [base64.b64encode(b"mp3").decode()]})
        raise AssertionError(request.url.path)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle_req)) as http:
            sarvam = SarvamClient("fixture-key", http)
            transcript, lang_code = await sarvam.stt(b"voice", "audio/webm", code)
            audio = await sarvam.tts("hello", code)
            return transcript, lang_code, audio

    transcript, lang_code, audio = asyncio.run(run())
    assert transcript == "ok" and lang_code == expected and audio == b"mp3"
    assert expected.encode() in captured["stt"]
    assert captured["tts"]["language_code"] == expected
    assert captured["tts"]["enable_preprocessing"] is True
    if code == "ml":  # No v4 personas for Malayalam yet.
        assert (captured["tts"]["model"], captured["tts"]["speaker"]) == ("bulbul:v3", SARVAM_SPEAKERS[code])
    else:
        assert captured["tts"]["model"] == "bulbul:v4-flash"
        assert captured["tts"]["speaker"].split("_")[1] in (code, "enhi")


@pytest.mark.parametrize("unknown", ["xx", "fr", "fr-FR", "", None, "123"])
def test_unknown_lang_falls_back_to_english(unknown):
    assert normalize_lang(unknown) == "en"
    assert sarvam_lang(unknown) == "en-IN"

    seen_tts = {}
    seen_stt_body = []

    def handle_req(request):
        if request.url.path == "/speech-to-text":
            seen_stt_body.append(request.content)
            return httpx.Response(200, json={"transcript": "hello", "language_code": "en-IN"})
        if request.url.path == "/text-to-speech":
            seen_tts.update(json.loads(request.content))
            return httpx.Response(200, json={"audios": [base64.b64encode(b"mp3").decode()]})
        raise AssertionError(request.url.path)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle_req)) as http:
            sarvam = SarvamClient("fixture-key", http)
            await sarvam.stt(b"voice", "audio/webm", unknown or "unknown-lang")
            await sarvam.tts("hello", unknown or "unknown-lang")

    asyncio.run(run())
    assert b"en-IN" in seen_stt_body[0]
    assert seen_tts["language_code"] == "en-IN"
    assert seen_tts["speaker"] == "shubh_enhi_ads"


@pytest.mark.parametrize("code", SUPPORTED_LANGS)
def test_set_lang_accepts_all_supported_codes(code):
    session = Session()
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(handle(session, send, Agent(None), None, {"type": "set_lang", "lang": code}))
    assert session.lang == session.selected_lang == code


def test_set_lang_unknown_falls_back_to_english_and_ws_works(monkeypatch):
    for name in ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["type"] == "hello"
            socket.send_json({"type": "set_lang", "lang": "kn"})
            socket.send_json({"type": "user_text", "text": "ನಾನು ಟಿಫಿನ್ ಕೆಲಸ ಮಾಡುತ್ತೇನೆ"})
            assert socket.receive_json() == {"type": "thinking", "on": True}
            assert socket.receive_json()["type"] == "transcript"
            msg = socket.receive_json()
            assert msg["lang"] == "kn"
            assert socket.receive_json() == {"type": "thinking", "on": False}

            socket.send_json({"type": "set_lang", "lang": "es"})
            socket.send_json({"type": "user_text", "text": "Hello"})
            assert socket.receive_json() == {"type": "thinking", "on": True}
            assert socket.receive_json()["type"] == "transcript"
            msg2 = socket.receive_json()
            assert msg2["lang"] == "en"
            assert socket.receive_json() == {"type": "thinking", "on": False}


@pytest.mark.parametrize(("sample", "current", "expected"), [
    ("Hello", "en", "en"),
    ("नमस्ते", "hi", "hi"),
    ("ನಮಸ್ಕಾರ", "kn", "kn"),
    ("નમસ્તે", "gu", "gu"),
    ("নমস্কার", "bn", "bn"),
    ("नमस्कार", "mr", "mr"),
    ("నమస్కారం", "te", "te"),
    ("வணக்கம்", "ta", "ta"),
    ("ਸਤ ਸ੍ਰੀ ਅਕਾਲ", "pa", "pa"),
    ("നമസ്കാരം", "ml", "ml"),
    ("50000", "kn", "kn"),
])
def test_detect_lang_handles_all_ten_scripts(sample, current, expected):
    assert detect_lang(sample, current=current) == expected


@pytest.mark.parametrize(("lang", "native", "romanized"), [
    ("mr", "होय।", "ho, barobar"),
    ("kn", "ಹೌದು, ಸರಿ.", "haudu, sari"),
    ("gu", "હા, સાચું છે.", "haa sachu chhe"),
    ("bn", "হ্যাঁ, ঠিক আছে।", "hya, thik ache"),
    ("te", "అవును, సరే.", "avunu, sare"),
    ("ta", "ஆம், சரி.", "aam, sari"),
    ("pa", "ਹਾਂ ਜੀ।", "haan ji"),
    ("ml", "അതെ, ശരി.", "athe, shari"),
    ("hi", "हाँ, सही है।", "haan sahi hai"),
])
@pytest.mark.parametrize("form", ["native", "romanized", "correction"])
def test_selected_language_accepts_only_a_plain_affirmative(ws_client, lang, native, romanized, form):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."),
        calls(function_call("fill_portal", names=["name"])),
        say(native),
    )
    reply = {"native": native, "romanized": romanized, "correction": f"{native} Sunita Mehta"}[form]
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "set_lang", "lang": lang})
        initial = send_turn(socket, "user_text", text="Sunita Devi")
        card = next(event for event in initial if event["type"] == "readback")
        events = send_turn(socket, "user_text", text=reply, card=card["id"])
    state, user = responses.calls[2]["input"][-2:]
    assert user["content"] == reply
    assert f"Owner language: {LANG_NAMES[lang]} ({lang})" in state["content"]
    # The voice follows the language the reply is written in.
    assert next(event for event in events if event["type"] == "assistant")["lang"] == lang
    kinds = {event["type"] for event in events}
    if form == "correction":
        assert {"readback_confirmed", "portal_fill"}.isdisjoint(kinds)
    else:
        assert {"readback_confirmed", "portal_fill"} <= kinds


def test_romanized_hindi_follows_the_owner_not_the_picker(ws_client):
    class LatinSpeech(ScriptedSpeech):
        async def stt(self, audio, mime, lang=None, *, keyterms=()):
            assert lang is None  # Sarvam detects the language.
            return "mera naam Ayush hai", "en-IN"

    agent, responses = make_agent(say("नमस्ते Ayush! आपका business क्या है?"))
    with ws_client(agent, LatinSpeech()) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "set_lang", "lang": "en"})
        events = send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
    state = responses.calls[0]["input"][-2]["content"]
    assert "Owner language: Hindi (hi)" in state and "Hinglish" in state
    assert next(event for event in events if event["type"] == "assistant")["lang"] == "hi"
