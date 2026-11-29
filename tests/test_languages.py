import asyncio
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import Agent
from app.main import app, handle
from app.sarvam import SARVAM_LANGS, SARVAM_SPEAKERS, SUPPORTED_LANGS, SarvamClient, normalize_lang, sarvam_lang
from app.session import Session, detect_lang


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
    assert captured["tts"]["speaker"] == SARVAM_SPEAKERS[code]
    assert captured["tts"]["model"] == "bulbul:v3"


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
    assert seen_tts["speaker"] == SARVAM_SPEAKERS["en"]


@pytest.mark.parametrize("code", SUPPORTED_LANGS)
def test_set_lang_accepts_all_supported_codes(code):
    session = Session()
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(handle(session, send, Agent(None), None, {"type": "set_lang", "lang": code}))
    assert session.lang == code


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
