"""Phase A: the reply follows the owner's language, speech uses Sarvam v4, and text arrives before audio."""

import asyncio
import base64
import json

import httpx
import pytest

from app.language import explicit_switch, owner_lang, reply_lang
from app.sarvam import SarvamClient
from app.session import Fact, Session
from app.voices import gender_note, voice_for
from tests.conftest import ScriptedSpeech, make_agent, say, send_turn


@pytest.mark.parametrize(("text", "stt", "current", "expected"), [
    ("Namaste, mera naam Ayush hai, aap meri kya madad kar sakte hain?", "", "en", ("hi", "hinglish")),
    ("Main ghar se tiffin service chalata hoon", "", "en", ("hi", "hinglish")),
    ("मेरा phone number है 9840950950", "hi-IN", "en", ("hi", "hinglish")),
    ("मैं टिफ़िन का काम करता हूँ", "hi-IN", "en", ("hi", "native")),
    ("My name is Aayush and I run a shop", "en-IN", "hi", ("en", "english")),
    ("Okay", "en-IN", "hi", ("hi", "unclear")),
    ("haan", "", "en", ("en", "unclear")),
    ("Sunita Devi", "", "hi", ("hi", "unclear")),
    ("421301", "", "hi", ("hi", "unclear")),
    ("haan ji", "", "pa", ("pa", "romanized")),
    ("ನಾನು ಟಿಫಿನ್ ಕೆಲಸ ಮಾಡುತ್ತೇನೆ", "", "en", ("kn", "native")),
    ("होय, बरोबर", "mr-IN", "mr", ("mr", "native")),
])
def test_owner_language_table(text, stt, current, expected):
    assert owner_lang(text, stt, current) == expected


@pytest.mark.parametrize(("text", "lang"), [
    ("Can you speak to me in Hindi?", "hi"),
    ("speak hindi please", "hi"),
    ("हिंदी में बोलो", "hi"),
    ("Hindi mein baat karo", "hi"),
    ("English please", "en"),
    ("please reply in english", "en"),
    ("angrezi me bolo", "en"),
    ("Tamil", "ta"),
    ("switch to Marathi", "mr"),
])
def test_explicit_language_requests(text, lang):
    assert explicit_switch(text) == lang


@pytest.mark.parametrize("text", [
    "My name is Aayush", "PAN pe naam English mein hai", "Hindustan Traders", "mera naam Aayush hai",
])
def test_ordinary_messages_are_not_language_requests(text):
    assert explicit_switch(text) is None


def test_reply_language_picks_the_voice():
    assert reply_lang("नमस्ते Ayush! आपका business क्या है?", "en") == "hi"
    assert reply_lang("Great, what's the shop called?", "hi") == "en"
    assert reply_lang("ನಮಸ್ಕಾರ", "en") == "kn"
    assert reply_lang("₹50,000", "mr") == "mr"


def run_turns(ws_client, replies, messages, picker="en"):
    agent, responses = make_agent(*[say(reply) for reply in replies])
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "set_lang", "lang": picker})
        turns = [send_turn(socket, "user_text", text=text) for text in messages]
    states = [call["input"][-2]["content"] for call in responses.calls]
    return turns, states


def test_picker_english_then_hinglish_gets_a_hinglish_reply_in_the_hindi_voice(ws_client):
    turns, states = run_turns(ws_client, ["नमस्ते Ayush! आप क्या काम करते हो?"], ["mera naam Ayush hai"])
    assert "Owner language: Hindi (hi)" in states[0] and "Hinglish" in states[0]
    assert "start-screen pick English" in states[0]
    assert next(e for e in turns[0] if e["type"] == "assistant")["lang"] == "hi"


def test_asking_for_hindi_switches_and_sticks(ws_client):
    _, states = run_turns(
        ws_client, ["ज़रूर!", "अच्छा।", "ठीक है।"],
        ["Can you speak to me in Hindi?", "My name is Aayush and I run a shop", "Okay"],
    )
    assert all("Owner language: Hindi (hi)" in state for state in states)
    assert all("asked for Hindi" in state for state in states)


def test_new_conversation_keeps_the_picked_language(ws_client):
    agent, responses = make_agent(say("ठीक है।"), say("ठीक है।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "set_lang", "lang": "hi"})
        send_turn(socket, "user_text", text="Sunita Devi")
        socket.send_json({"type": "reset"})
        send_turn(socket, "user_text", text="Sunita Devi")
    assert "Owner language: Hindi (hi)" in responses.calls[1]["input"][-2]["content"]
    assert "start-screen pick Hindi" in responses.calls[1]["input"][-2]["content"]


def test_stt_request_uses_codemix_autodetect_and_keyterms_without_secrets():
    session = Session()
    session.store_vault("aadhaar", "234123412346")
    for name, value in [("name", "Aayush Khare"), ("business_name", "Aayush's Kitchen"),
                        ("address_village", "Shahad"), ("bank_name", "Kotak Mahindra Bank"),
                        ("address_flat", "Flat 234123412346"), ("pin", "421103")]:
        session.facts[name] = Fact(value, "pending")
    seen = {}

    def handler(request):
        seen["body"] = request.content
        return httpx.Response(200, json={"transcript": "haan", "language_code": "hi-IN"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            sarvam = SarvamClient("fixture-key", http)
            return await sarvam.stt(b"voice", "audio/webm", session.lang_lock, keyterms=session.keyterms())

    assert asyncio.run(run()) == ("haan", "hi-IN")
    body = seen["body"].decode()
    for field, value in [("model", "saaras:v4"), ("mode", "codemix"), ("language_code", "unknown")]:
        assert f'name="{field}"\r\n\r\n{value}\r\n' in body
    terms = json.loads(body.split('name="keyterms"\r\n\r\n', 1)[1].split("\r\n", 1)[0])
    assert terms == ["Aayush Khare", "Aayush's Kitchen", "Shahad", "Kotak Mahindra Bank"]
    assert "234123412346" not in body


def tts_call(lang, statuses=(200,)):
    payloads = []

    def handler(request):
        payloads.append(json.loads(request.content))
        status = statuses[min(len(payloads) - 1, len(statuses) - 1)]
        if status != 200:
            return httpx.Response(status, json={"error": "bad speaker"})
        return httpx.Response(200, json={"audios": [base64.b64encode(b"mp3").decode()]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await SarvamClient("fixture-key", http).tts("Aapka 10-digit mobile number", lang)

    return asyncio.run(run()), payloads


def test_tts_uses_v4_flash_hinglish_voice_with_preprocessing():
    audio, (payload,) = tts_call("hi")
    assert audio == b"mp3"
    assert payload["model"] == "bulbul:v4-flash" and payload["speaker"] == "shubh_enhi_ads"
    assert payload["enable_preprocessing"] is True and payload["language_code"] == "hi-IN"


def test_malayalam_always_uses_v3_and_a_rejected_persona_falls_back_to_v3():
    assert voice_for("ml") == ("bulbul:v3", "shubh")
    _, (payload,) = tts_call("ml")
    assert payload["model"] == "bulbul:v3" and payload["speaker"] == "shubh"
    audio, payloads = tts_call("ta", statuses=(400, 200))
    assert audio == b"mp3"
    assert [(p["model"], p["speaker"]) for p in payloads] == [
        ("bulbul:v4-flash", "aravind_ta_ads"), ("bulbul:v3", "shubh"),
    ]


def test_speaker_override_and_voice_gender_reach_the_prompt(monkeypatch):
    monkeypatch.setenv("SARVAM_TTS_SPEAKER", "simran_enhi_customer")
    _, (payload,) = tts_call("en")
    assert payload["speaker"] == "simran_enhi_customer"
    assert "दूँगी" in gender_note()
    monkeypatch.delenv("SARVAM_TTS_SPEAKER")
    assert "दूँगा" in gender_note()


def test_reply_text_arrives_before_its_audio(ws_client):
    class Voice(ScriptedSpeech):
        async def tts(self, text, lang):
            return b"mp3"

    agent, _ = make_agent(say("बढ़िया! आप क्या काम करते हो?"))
    with ws_client(agent, Voice()) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste ji, mera naam Ayush hai")
    kinds = [event["type"] for event in events]
    text = events[kinds.index("assistant")]
    audio = events[kinds.index("assistant_audio")]
    assert kinds.index("assistant") < kinds.index("assistant_audio")
    assert text["audio"] == "pending" and text["audio_b64"] is None
    assert audio == {"type": "assistant_audio", "id": text["id"], "b64": base64.b64encode(b"mp3").decode(),
                     "mime": "audio/mpeg"}


def test_failed_tts_still_answers_the_audio_promise(ws_client):
    class Broken(ScriptedSpeech):
        async def tts(self, text, lang):
            raise httpx.ConnectError("down")

    agent, _ = make_agent(say("Got it."))
    with ws_client(agent, Broken()) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="My name is Aayush")
    audio = next(event for event in events if event["type"] == "assistant_audio")
    assert audio["b64"] is None
