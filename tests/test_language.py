"""Languages: the picker, which language the owner speaks and the reply follows, explicit switches, and
Sarvam's language codes and speakers."""

import asyncio
import base64
import json
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import Agent
from app.main import app, document_note, handle
from app.sarvam import (
    SARVAM_LANGS,
    SUPPORTED_LANGS,
    V3_SPEAKERS,
    SarvamClient,
    gender_note,
    normalize_lang,
    sarvam_lang,
    voice_for,
)
from app.session import (
    LANG_NAMES,
    Fact,
    Session,
    explicit_switch,
    owner_lang,
    reply_lang,
)
from app.tools import ToolRunner
from tests.conftest import (
    ScriptedSpeech,
    calls,
    function_call,
    make_agent,
    say,
    send_turn,
)

# ------------------------------------------------------------------------------------------------------------
# test_languages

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

    captured = {}

    def handle_req(request):
        if request.url.path == "/speech-to-text":
            captured["stt"] = request.content
            return httpx.Response(200, json={"transcript": "ok", "language_code": expected})
        if request.url.path == "/text-to-speech/stream":
            captured["tts"] = json.loads(request.content)
            return httpx.Response(200, content=b"mp3")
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
        assert (captured["tts"]["model"], captured["tts"]["speaker"]) == ("bulbul:v3", V3_SPEAKERS["male"])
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
        if request.url.path == "/text-to-speech/stream":
            seen_tts.update(json.loads(request.content))
            return httpx.Response(200, content=b"mp3")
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
def test_owner_lang_handles_all_ten_scripts(sample, current, expected):
    assert owner_lang(sample, current=current)[0] == expected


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
@pytest.mark.parametrize("form", ["native", "romanized"])
def test_a_card_reply_keeps_the_picked_language(ws_client, lang, native, romanized, form):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."),
        calls(function_call("confirm_fields", names=["name"])),
        say(native),
    )
    reply = native if form == "native" else romanized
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
    assert {"readback_confirmed", "portal_fill"} <= {event["type"] for event in events}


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


# ------------------------------------------------------------------------------------------------------------
# Phase A: the reply follows the owner's language, speech uses Sarvam v4, and text arrives before audio.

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
        assert request.url.path == "/text-to-speech/stream"
        return httpx.Response(200, content=b"mp3")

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


# ------------------------------------------------------------------------------------------------------------
# Sarvam speech and document responses, with the HTTP client faked.

def test_speech_and_ocr_responses_are_parsed():
    archive = BytesIO()
    with ZipFile(archive, "w") as zip_file:
        zip_file.writestr("pages/001.md", "NAME: Sunita Devi\n| Account Number | 90000000000 |\nIFSC: DEMO0000042")
    paths = []

    def handle_req(request):
        assert request.headers["api-subscription-key"] == "fixture-key"
        paths.append(request.url.path)
        match request.url.path:
            case "/speech-to-text":
                assert b"saaras:v4" in request.content and b"codemix" in request.content
                return httpx.Response(200, json={"transcript": "haan", "language_code": "hi-IN"})
            case "/text-to-speech/stream":
                payload = json.loads(request.content)
                assert len(payload["text"]) == 1500
                assert payload["language_code"] == "hi-IN" and payload["output_audio_codec"] == "mp3"
                return httpx.Response(200, content=b"ab")
            case "/doc-ai/v1/job/parse":
                assert b"image/png" in request.content
                return httpx.Response(200, json={"job_id": "mock"})
            case "/doc-ai/v1/job/mock/status":
                return httpx.Response(200, json={"status": "completed"})
            case "/doc-ai/v1/job/mock/results":
                assert request.url.params["format"] == "md"
                return httpx.Response(200, content=archive.getvalue())
        raise AssertionError(request.url.path)

    async def run():
        events = []

        async def send(event):
            events.append(event)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle_req)) as http:
            sarvam = SarvamClient("fixture-key", http)
            assert await sarvam.stt(b"voice", "audio/webm;codecs=opus") == ("haan", "hi-IN")
            assert await sarvam.tts("a" * 1600, "hi") == b"ab"
            fields = await sarvam.ocr(b"photo", "image/png", "passbook")
        session = Session()
        note = await document_note(session, send, "passbook", fields)
        assert "90000000000" not in note
        assert "Sunita Devi" in note and "DEMO0000042" in note and "[BANK ACCOUNT ✓" in note
        assert events == [{"type": "field", "name": "bank_account", "status": "pending", "display": "XXXX XXXX 0000"}]
        assert (await ToolRunner(session, send).run("fill_portal", {"names": ["bank_account"]})).startswith("refused:")

    asyncio.run(run())
    assert paths[-3:] == ["/doc-ai/v1/job/parse", "/doc-ai/v1/job/mock/status", "/doc-ai/v1/job/mock/results"]


def test_every_static_ui_key_has_all_ten_languages():
    import re
    from pathlib import Path

    web = Path(__file__).resolve().parent.parent / "web"
    html = (web / "index.html").read_text()
    strings_js = (web / "i18n-strings.js").read_text()
    base_js = (web / "base.js").read_text()
    keys = set(re.findall(r'data-i18n(?:-(?:ph|aria|title))?="([^"]+)"', html))
    assert {"pickerTitle", "pickerSub", "welcomeHello", "welcomeSub", "watchDemo", "llmBanner", "pressMic"} <= keys
    for lang in ("en", "hi", "kn", "gu", "bn", "mr", "te", "ta", "pa", "ml"):
        for key in keys:
            pattern = rf"\b{re.escape(key)}:"
            assert re.search(pattern, strings_js) or re.search(pattern, base_js), (lang, key)
    for key in ("portalClosedNotice", "reopenForm"):
        assert len(re.findall(rf"\b{key}:", strings_js)) == 10



# ------------------------------------------------------------------------------------------------------------
# Reply audio: Ogg Opus when the browser asked for it (/ws?audio=opus), MP3 otherwise.

def test_opus_payload_sets_the_rate_and_bitrate_opus_needs():
    sarvam = SarvamClient("fixture-key", None)
    mp3 = sarvam.tts_payload("Namaste ji", "hi")
    opus = sarvam.tts_payload("Namaste ji", "hi", codec="opus")
    assert mp3["output_audio_codec"] == "mp3" and "speech_sample_rate" not in mp3
    assert opus["output_audio_codec"] == "opus"
    assert opus["speech_sample_rate"] == 24000 and opus["output_audio_bitrate"] == "32k"


@pytest.mark.parametrize("query, codec, mime", [("?audio=opus", "opus", "audio/ogg"), ("", "mp3", "audio/mpeg"),
                                                ("?audio=flac", "mp3", "audio/mpeg")])
def test_reply_audio_follows_the_browser_choice_across_reset(ws_client, query, codec, mime):
    class Speech(ScriptedSpeech):
        def __init__(self):
            super().__init__()
            self.codecs = []

        async def tts(self, text, lang, codec="mp3"):
            self.codecs.append(codec)
            return b"clip"

    speech = Speech()
    agent, _ = make_agent(say("Namaste ji, aapka swagat hai."), say("Phir se namaste ji."))
    with ws_client(agent, speech) as client, client.websocket_connect(f"/ws{query}") as socket:
        socket.receive_json()
        first = send_turn(socket, "user_text", text="namaste")
        socket.send_json({"type": "reset"})
        second = send_turn(socket, "user_text", text="namaste")
    chunks = [event for event in first + second if event["type"] == "audio_chunk"]
    assert len(chunks) == 2 and {chunk["mime"] for chunk in chunks} == {mime}
    assert set(speech.codecs) == {codec}



UI_LANGS = ("en", "hi", "gu", "bn", "mr", "pa", "kn", "te", "ta", "ml")
SAME_AS_ENGLISH = {"f_pan", "f_gstin", "f_ifsc"}  # Official terms, written the same in every language.


def string_tables():
    """Every table of UI strings in the web scripts, as {lang: {key: text}}. Reads the JS source directly."""
    import json
    import re
    from pathlib import Path

    web = Path(__file__).resolve().parent.parent / "web"
    tables = []
    for name in ("i18n-strings.js", "i18n-fields.js", "i18n-notices.js", "base.js"):
        source = (web / name).read_text()
        table = {}
        for match in re.finditer(r"\b(en|hi|gu|bn|mr|pa|kn|te|ta|ml): \{", source):
            depth, i, quoted = 0, match.end() - 1, False
            while True:  # Find the closing brace, skipping braces inside strings.
                ch = source[i]
                if quoted:
                    if ch == "\\":
                        i += 1
                    elif ch == '"':
                        quoted = False
                elif ch == '"':
                    quoted = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            block = source[match.end():i]
            pairs = re.findall(r'(?:^|[,{])\s*([A-Za-z_]+): ("(?:[^"\\]|\\.)*")', block, re.M)
            if match.group(1) == "en" and table:
                tables.append((name, table))
                table = {}
            table[match.group(1)] = {key: json.loads(text) for key, text in pairs}
        if table:
            tables.append((name, table))
    return tables


@pytest.mark.parametrize("code", UI_LANGS)
def test_every_ui_string_is_written_in_each_language(code):
    tables = string_tables()
    assert len(tables) >= 6  # i18n-strings, fields, notices, and the three blocks in base.js.
    for name, table in tables:
        english = table["en"]
        assert code in table, (name, code)
        words = table[code]
        assert set(words) == set(english), (name, code, set(english) ^ set(words))
        assert all(text.strip() for text in words.values()), (name, code)
        if code != "en":  # Nothing falls back to English, apart from official terms.
            assert {key for key in english if words[key] == english[key]} <= SAME_AS_ENGLISH, (name, code)


def test_the_fixed_spots_have_their_keys_in_every_language():
    tables = dict((name, table) for name, table in string_tables() if name != "base.js")
    fields = ["f_" + field for field in ("aadhaar", "name", "mobile", "email", "social_category", "gender", "divyang",
              "organisation_type", "pan", "pan_name", "pan_dob", "itr_filed", "gstin", "investment", "turnover",
              "business_name", "incorporation_date", "start_date", "activity", "nic_code", "workers_male",
              "workers_female", "workers_other", "address_flat", "address_premises", "address_village",
              "address_block", "address_road", "address_city", "pin", "state", "district", "bank_name", "ifsc",
              "bank_account")]
    assert {"otpTitle", "otpHint", "otpErr"} <= set(tables["i18n-strings.js"]["ta"])
    assert set(fields) <= set(tables["i18n-fields.js"]["kn"])
    for code in UI_LANGS:
        assert set(tables["i18n-notices.js"][code]) == set(tables["i18n-notices.js"]["en"])


def test_no_pop_up_or_label_is_written_in_english_in_the_code():
    import re
    from pathlib import Path

    web = Path(__file__).resolve().parent.parent / "web"
    for name in ("app.js", "cards.js", "chat.js", "live.js", "portal.js", "recorder.js", "screens.js", "sheets.js",
                 "speech.js"):
        source = (web / name).read_text()
        assert not re.search(r'showToast\(\s*["\'`]', source), name
        assert not re.search(r'appendErrorBubble\(\s*["\'`]', source), name
        assert not re.search(r'setAttribute\("aria-label",\s*["\'`]', source), name

def test_every_server_error_message_has_a_translation_key():
    import ast
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    notices = (root / "web" / "i18n-notices.js").read_text()
    english = notices[notices.index("en: {"):notices.index("hi: {")]
    translated = {ast.literal_eval(value) for value in re.findall(r"\berr[A-Za-z]+: (\".*?\")(?:,|\n)", english)}
    sent = set()
    for path in (root / "app").glob("*.py"):
        sent |= set(re.findall(r'"message": "([^"]+)"', path.read_text()))
    from app.main import LOCKED

    sent.add(LOCKED)
    protocol = {"Send a JSON message.", "Unrecognized message type."}  # A client bug, never the owner's doing.
    assert sent - protocol <= translated, sorted(sent - protocol - translated)
