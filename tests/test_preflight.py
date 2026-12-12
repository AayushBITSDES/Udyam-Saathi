"""scripts/preflight.py: the pre-stage check's settings, secrets and provider checks. Provider calls go through the
real OpenAI SDK and the app's own SarvamClient over a mock HTTP transport. The server checks are in
tests/test_preflight_server.py."""

import asyncio
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import AsyncOpenAI, OpenAIError
from websockets.exceptions import InvalidProxyStatus, InvalidStatus
from websockets.http11 import Response as WSResponse

from app.agent import Agent
from app.sarvam import SarvamClient
from tests.test_speech import FakeRealtime

SPEC = importlib.util.spec_from_file_location("preflight", Path(__file__).parent.parent / "scripts" / "preflight.py")
preflight = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preflight)

KEY = "sk-test-0123456789abcdef"
SARVAM_KEY = "sv-test-fedcba9876543210"
PROVIDER_ENV = (
    "OPENAI_API_KEY", "SARVAM_API_KEY", "LLM_PROVIDER", "LLM_MODEL", "OPENAI_MODEL", "LLM_BASE_URL",
    "LLM_MAX_OUTPUT_TOKENS", "OPENAI_STREAM", "LIVE_MODE", "PORTAL_MODE", "PORTAL_TARGET", "ACCESS_CODE",
    "SARVAM_TTS_MODEL", "SARVAM_TTS_SPEAKER",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in PROVIDER_ENV:
        monkeypatch.delenv(name, raising=False)


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------------------------------------------------
# Settings and secrets.

def test_env_file_fills_only_what_is_unset_like_uvicorn(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("OPENAI_API_KEY=from-file\nLLM_MODEL='glm5.3'\n# A comment\nSARVAM_API_KEY=\n", encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "from-shell")
    for name in ("LLM_MODEL", "SARVAM_API_KEY"):  # Restored to unset after the test.
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    assert preflight.load_env(env)
    assert os.environ["OPENAI_API_KEY"] == "from-shell"
    assert os.environ["LLM_MODEL"] == "glm5.3"
    assert os.environ["SARVAM_API_KEY"] == ""
    assert not preflight.load_env(tmp_path / "missing.env")


def test_settings_fail_without_keys_and_flag_the_official_site(tmp_path, monkeypatch):
    results = {r.name: r for r in preflight.check_settings(False, tmp_path / ".env")}
    assert results["Model key"].status == preflight.FAIL and results["Sarvam key"].status == preflight.FAIL
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setenv("PORTAL_TARGET", "official")
    monkeypatch.setenv("LIVE_MODE", "0")
    results = {r.name: r for r in preflight.check_settings(True, tmp_path / ".env")}
    assert results["Model key"].status == results["Sarvam key"].status == preflight.PASS
    assert results["Hands-free"].status == preflight.WARN
    # In iframe mode the server ignores PORTAL_TARGET (official_configured): practice form, Demo on.
    assert results["Portal"].status == preflight.PASS and "practice form, iframe mode" in results["Portal"].detail
    monkeypatch.setenv("PORTAL_MODE", "browser")
    results = {r.name: r for r in preflight.check_settings(True, tmp_path / ".env")}
    assert results["Portal"].status == preflight.WARN and "real government site" in results["Portal"].detail
    assert KEY not in json.dumps([vars(r) for r in results.values()])


def test_no_printed_line_carries_a_secret_even_when_an_error_echoes_it(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setenv("ACCESS_CODE", "stage-code-42")

    async def leaky_model():
        raise preflight.CheckFailed(f"provider said: bad key {KEY}")

    async def leaky_voice(sarvam, lang):
        raise preflight.CheckFailed(f"key {SARVAM_KEY} refused")

    async def leaky_realtime(sarvam):
        return f"code stage-code-42 ok with {SARVAM_KEY}, link code link-code-77"

    monkeypatch.setattr(preflight, "check_model", leaky_model)
    monkeypatch.setattr(preflight, "check_voice", leaky_voice)
    monkeypatch.setattr(preflight, "check_realtime", leaky_realtime)
    lines = []
    args = SimpleNamespace(env_file=tmp_path / ".env", url="http://127.0.0.1:9", code="link-code-77", langs=["kn"],
                           timeout=5, no_server=True, no_turn=False)
    assert run(preflight.run(args, out=lines.append)) == 1
    printed = "\n".join(lines)
    assert "***" in printed
    for secret in (KEY, SARVAM_KEY, "stage-code-42", "link-code-77"):  # The last only in the pasted link.
        assert secret not in printed
    assert "1 failed" not in printed and "2 failed: Model, Voice + speech-to-text (kn)" in printed


def test_a_secret_cut_short_in_a_long_error_is_still_not_printed(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)

    async def long_error():  # The key straddles the point where the detail is cut to 120 characters.
        raise RuntimeError("upstream said: " + "x" * 80 + f" bad key {KEY}")

    monkeypatch.setattr(preflight, "check_model", long_error)
    lines = []
    args = SimpleNamespace(env_file=tmp_path / ".env", url="http://127.0.0.1:9", code="", langs=["en"],
                           timeout=5, no_server=True, no_turn=False)
    run(preflight.run(args, out=lines.append))
    model = next(line for line in lines if "Model:" in line)
    assert KEY[:8] not in model and model.endswith("bad key ***"), model


def test_a_number_in_a_setting_named_tokens_is_not_taken_for_a_secret(monkeypatch):
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "4096")
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("ACCESS_CODE", "stage-code-42")
    secrets = preflight.secret_values()
    assert KEY in secrets and "stage-code-42" in secrets and "4096" not in secrets


def test_the_model_key_line_names_the_key_the_provider_needs(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)  # Not enough: the provider was chosen.
    model = {r.name: r for r in preflight.check_settings(False, tmp_path / ".env")}["Model key"]
    assert model.status == preflight.FAIL and "set OPENAI_API_KEY (" in model.detail


def test_langs_option(capsys):
    assert preflight.parse_langs("kn, ta,kn") == ["kn", "ta"]
    assert len(preflight.parse_langs("all")) == 10
    with pytest.raises(SystemExit):
        preflight.main(["--langs", "xx", "--no-server"])
    assert "languages are" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------------------
# The model, through the real OpenAI SDK over a mock transport.

def sse(*events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def completed(text, status="completed", **extra):
    message = {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed",
               "content": [{"type": "output_text", "text": text, "annotations": []}]}
    return {"id": "resp_1", "object": "response", "created_at": 0, "model": "m", "status": status,
            "output": [message] if text else [], "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            **extra}


def openai_client(handler):
    return AsyncOpenAI(api_key=KEY, base_url="https://api.openai.com/v1", max_retries=0,
                       http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_model_check_sends_the_apps_own_request_and_reads_the_stream(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        body = sse({"type": "response.created", "sequence_number": 0, "response": completed("", "in_progress")},
                   {"type": "response.completed", "sequence_number": 1, "response": completed("Ready to help.")})
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    detail = run(preflight.check_model(openai_client(handler)))
    assert 'done in' in detail and '"Ready to help."' in detail
    assert seen["stream"] is True and seen["model"] == "gpt-6-luna" and seen["store"] is False
    assert {tool["name"] for tool in seen["tools"]} >= {"save_field", "read_back", "fill_portal"}
    assert "Udyam" in seen["instructions"]


def test_model_check_without_streaming(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("OPENAI_STREAM", "0")

    def handler(request):
        assert "stream" not in json.loads(request.content)
        return httpx.Response(200, json=completed("Hello."))

    assert '"Hello."' in run(preflight.check_model(openai_client(handler)))


@pytest.mark.parametrize("status, body, says", [
    (401, {"error": {"message": f"Incorrect API key provided: {KEY}", "code": "invalid_api_key"}}, "key was refused"),
    (404, {"error": {"message": "The model does not exist", "code": "model_not_found"}}, "was not found"),
    (429, {"error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}}, "out of credit"),
    (500, {"error": {"message": "boom"}}, "HTTP 500"),
])
def test_model_check_names_the_providers_refusal(monkeypatch, status, body, says):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    client = openai_client(lambda request: httpx.Response(status, json=body))
    with pytest.raises(preflight.CheckFailed, match=says) as failed:
        run(preflight.check_model(client))
    assert KEY not in str(failed.value)


def test_model_check_reports_a_network_failure_and_a_failed_stream(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)

    def offline(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(preflight.CheckFailed, match="cannot reach api.openai.com"):
        run(preflight.check_model(openai_client(offline)))

    def failed(request):
        response = {**completed("", "failed"), "error": {"code": "server_error", "message": "overloaded"}}
        body = sse({"type": "response.failed", "sequence_number": 0, "response": response})
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    with pytest.raises(preflight.CheckFailed, match="overloaded"):
        run(preflight.check_model(openai_client(failed)))

    def cut_off(request):  # The stream ends with no completed event.
        body = sse({"type": "response.created", "sequence_number": 0, "response": completed("", "in_progress")})
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    with pytest.raises(preflight.CheckFailed, match="ended before"):
        run(preflight.check_model(openai_client(cut_off)))


def test_model_check_times_the_first_word_not_the_first_event(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)

    async def slow_stream():  # response.created at once, the first word 0.4s later (reasoning, say).
        yield sse({"type": "response.created", "sequence_number": 0, "response": completed("", "in_progress")})
        await asyncio.sleep(0.4)
        yield sse({"type": "response.output_text.delta", "sequence_number": 1, "item_id": "msg_1",
                   "output_index": 0, "content_index": 0, "delta": "Ready.", "logprobs": []},
                  {"type": "response.completed", "sequence_number": 2, "response": completed("Ready.")})

    def handler(request):
        return httpx.Response(200, content=slow_stream(), headers={"content-type": "text/event-stream"})

    detail = run(preflight.check_model(openai_client(handler)))
    first = float(detail.split("first token ")[1].split("s")[0])
    assert first >= 0.4, detail


def incomplete_reply(request):
    response = completed("Namaste! Main", "incomplete", incomplete_details={"reason": "max_output_tokens"})
    if json.loads(request.content).get("stream"):
        body = sse({"type": "response.incomplete", "sequence_number": 0, "response": response})
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})
    return httpx.Response(200, json=response)


def test_a_cut_off_streamed_reply_fails_because_the_app_fails_it(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "16")
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["max_output_tokens"])
        return incomplete_reply(request)

    with pytest.raises(preflight.CheckFailed, match="output limit of 16 tokens.*turns would fail"):
        run(preflight.check_model(openai_client(handler)))
    assert seen == [16]
    # The app itself, given the same stream, has no reply for the owner.
    agent = Agent(openai_client(handler))
    reply = SimpleNamespace(feed=None, separate=lambda: None, cancelled=False)
    with pytest.raises(OpenAIError, match="ended early"):
        run(agent._create([{"role": "user", "content": "hi"}], reply))


def test_a_cut_off_reply_without_streaming_is_a_warning(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("OPENAI_STREAM", "0")
    with pytest.raises(preflight.CheckWarning, match="cut off \\(it hit the provider's output limit\\)"):
        run(preflight.check_model(openai_client(incomplete_reply)))


@pytest.mark.parametrize("response, verdict, says", [
    # Reasoning used the whole budget: no text, and the app says it couldn't finish (Agent._run's NO_REPLY).
    (completed("", "incomplete", incomplete_details={"reason": "max_output_tokens"}), "CheckFailed", "before any text"),
    (completed(""), "CheckFailed", "with no text, so the app would say it couldn't finish"),
    ({**completed(""), "output": [{"type": "function_call", "id": "fc_1", "call_id": "c1", "name": "save_field",
                                   "arguments": "{}", "status": "completed"}]}, "CheckWarning", "called a tool"),
    ({**completed("", "incomplete", incomplete_details={"reason": "max_output_tokens"}),  # The app runs the tool.
      "output": [{"type": "function_call", "id": "fc_1", "call_id": "c1", "name": "save_field", "arguments": "{}",
                  "status": "completed"}]}, "CheckWarning", "cut off"),
])
def test_a_reply_without_text_without_streaming(monkeypatch, response, verdict, says):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("OPENAI_STREAM", "0")
    with pytest.raises(getattr(preflight, verdict), match=says):
        run(preflight.check_model(openai_client(lambda request: httpx.Response(200, json=response))))


# ------------------------------------------------------------------------------------------------------------
# Sarvam, through the app's own SarvamClient over a mock transport.

def sarvam_check(handler, coro_for):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await coro_for(SarvamClient(SARVAM_KEY, http))
    return run(go())


def test_voice_round_trip_uses_the_languages_own_voice_and_hears_it_back():
    calls = []

    def handler(request):
        calls.append(request)
        assert request.headers["api-subscription-key"] == SARVAM_KEY
        if request.url.path == "/text-to-speech/stream":
            return httpx.Response(200, content=voice_for_codec(request))
        form = request.content.decode("latin-1")
        assert 'name="language_code"\r\n\r\nkn-IN' in form and 'filename="audio.mp3"' in form
        assert b"ID3" in request.content  # The MP3, not the Opus.
        return httpx.Response(200, json={"transcript": "ಉದ್ಯಮ ಸಾಥಿಗೆ ಸುಸ್ವಾಗತ", "language_code": "kn-IN"})

    detail = sarvam_check(handler, lambda sarvam: preflight.check_voice(sarvam, "kn"))
    assert "Opus and MP3 voice" in detail and "heard back" in detail and "ಸುಸ್ವಾಗತ" in detail
    opus, mp3 = (json.loads(call.content) for call in calls[:2])
    # The phone's request (app/main.py ?audio=opus): same voice, Opus at 24 kHz and 32k.
    assert opus == SarvamClient(SARVAM_KEY, None).tts_payload(preflight.SAMPLES["kn"], "kn", codec="opus")
    assert opus["speaker"] == "chetan_kn_conversation" and opus["speech_sample_rate"] == 24000
    assert mp3["output_audio_codec"] == "mp3" and mp3["speaker"] == opus["speaker"]


def test_voice_check_warns_when_the_opus_audio_is_not_ogg():
    def handler(request):
        if request.url.path == "/text-to-speech/stream":
            return httpx.Response(200, content=b"ID3audio")
        return httpx.Response(200, json={"transcript": preflight.SAMPLES["hi"], "language_code": "hi-IN"})

    with pytest.raises(preflight.CheckWarning, match="not Ogg-wrapped"):
        sarvam_check(handler, lambda sarvam: preflight.check_voice(sarvam, "hi"))


def heard_back(transcript):
    def handler(request):
        if request.url.path == "/text-to-speech/stream":
            return httpx.Response(200, content=voice_for_codec(request))
        return httpx.Response(200, json={"transcript": transcript, "language_code": "kn-IN"})
    return handler


@pytest.mark.parametrize("transcript", ["Thank you for calling, how can I help?", "नमस्ते, आप कैसे हैं?"])
def test_voice_check_warns_when_speech_to_text_answers_in_another_script(transcript):
    with pytest.raises(preflight.CheckWarning, match="not in this language's script"):
        sarvam_check(heard_back(transcript), lambda s: preflight.check_voice(s, "kn"))


@pytest.mark.parametrize("lang, transcript", [
    ("kn", "Udyam Saathi ಸುಸ್ವಾಗತ!"), ("kn", "Udyam Saathige ಸುಸ್ವಾಗತ"), ("te", "Udyam Saathiki స్వాగతం"),
    ("ta", "Udyam Saathikku நல்வரவு"), ("ml", "Udyam Saathiyilekku സ്വാഗതം"), ("ml", "Udhyam Saaththiyilekku സ്വാഗതം"), ("hi", "Udyam Saathi में आपका स्वागत है"),
    ("en", "Welcome to उद्यम साथी"), ("ml", "Udhayam Saaththiyilekku സ്വാഗതം"), ("ta", "Udhyam Saathi க்கு நல்வரவு"),
    ("hi", "Udyam साथी में आपका स्वागत है"), ("kn", "ಉದ್ಯಮ Saathige ಸುಸ್ವಾಗತ"), ("en", "Welcome to Udyam साथी"),
])
def test_voice_check_passes_the_sample_with_the_name_in_another_script(lang, transcript):
    # Codemix speech-to-text may write the name in Latin letters: neither a failure nor a warning.
    assert transcript in sarvam_check(heard_back(transcript), lambda s: preflight.check_voice(s, lang))


def test_vowel_signs_and_viramas_count_as_letters():
    # Python's \\w drops them: "സ്വാഗതം" would count as 4 letters beside "UdyamSaathi"'s 11.
    assert preflight.own_script_share("Udyam Saathi സ്വാഗതം", "ml") > 0.35
    assert preflight.heard_ratio("ಕಿವಿ", "ಕುವು") < 1


@pytest.mark.parametrize("lang, transcript", [
    ("kn", "ನಮಸ್ಕಾರ ನೀವು ಹೇಗಿದ್ದೀರಿ ಇವತ್ತು"), ("kn", "Hello ನಮಸ್ಕಾರ ನೀವು ಹೇಗಿದ್ದೀರಿ"), ("kn", "Thank you ಸರ್"),
    ("kn", "Thank you ಸ್ವಾಗತ"), ("hi", "Hello, how are you, सब ठीक है"), ("hi", "Thank you आपका"),
    ("bn", "Hello দাদা"), ("mr", "Hello, आहे"), ("kn", "Hello my name is Ravi ಸ್ವಾಗತ"),
    ("kn", "Welcome to Udyam Saathi ಸುಸ್ವಾಗತ"), ("kn", "नमस्ते आप कैसे हैं ಸುಸ್ವಾಗತ"),
    ("en", "Udyam Saathi में आपका स्वागत है"), ("en", "Welcome ಸ್ವಾಗತ"), ("en", "Welcome to नमस्ते"),
])
def test_voice_check_warns_when_it_hears_a_different_sentence_in_the_right_script(lang, transcript):
    with pytest.raises(preflight.CheckWarning, match="not the sample sentence"):
        sarvam_check(heard_back(transcript), lambda s: preflight.check_voice(s, lang))


def test_voice_check_keeps_the_voice_note_beside_a_different_sentence():
    def handler(request):
        if request.url.path == "/text-to-speech/stream":
            return httpx.Response(200, content=b"ID3audio")
        return httpx.Response(200, json={"transcript": "ನಮಸ್ಕಾರ ನೀವು ಹೇಗಿದ್ದೀರಿ", "language_code": "kn-IN"})

    with pytest.raises(preflight.CheckWarning, match="not Ogg-wrapped.*; not the sample sentence"):
        sarvam_check(handler, lambda s: preflight.check_voice(s, "kn"))


def test_voice_check_passes_the_sample_with_the_app_name_in_latin():
    heard = preflight.SAMPLES["hi"].replace("उद्यम साथी", "Udyam Saathi")
    assert "heard back" in sarvam_check(heard_back(heard), lambda s: preflight.check_voice(s, "hi"))


def voice_for_codec(request):
    return b"OggS-opus" if json.loads(request.content)["output_audio_codec"] == "opus" else b"ID3-mp3"


def test_voice_check_warns_when_sarvam_refuses_the_persona_and_v3_reads_it():
    models = []

    def handler(request):
        if request.url.path == "/text-to-speech/stream":
            payload = json.loads(request.content)
            models.append((payload["output_audio_codec"], payload["model"]))
            if payload["model"] != "bulbul:v3":
                return httpx.Response(400, json={"error": "speaker not allowed"})
            return httpx.Response(200, content=voice_for_codec(request))
        return httpx.Response(200, json={"transcript": "உத்யம் சாத்திக்கு நல்வரவு", "language_code": "ta-IN"})

    with pytest.raises(preflight.CheckWarning, match="uses bulbul:v3"):
        sarvam_check(handler, lambda sarvam: preflight.check_voice(sarvam, "ta"))
    assert models == [("opus", "bulbul:v4-flash"), ("opus", "bulbul:v3"), ("mp3", "bulbul:v4-flash"), ("mp3", "bulbul:v3")]


@pytest.mark.parametrize("lang, model, says", [
    ("ta", None, "refused aravind_ta_ads \\(bulbul:v4-flash\\) and shubh \\(bulbul:v3\\) \\(400\\)"),
    ("ml", None, "refused shubh \\(bulbul:v3\\) \\(400\\)"),  # Malayalam has only the v3 voice: no fallback.
    ("hi", "bulbul:v3", "refused shubh \\(bulbul:v3\\) \\(400\\)"),
])
def test_voice_check_names_the_voices_sarvam_refused(monkeypatch, lang, model, says):
    if model:
        monkeypatch.setenv("SARVAM_TTS_MODEL", model)

    def handler(request):
        return httpx.Response(400, json={"error": "speaker not allowed"})

    with pytest.raises(preflight.CheckFailed, match="opus voice: Sarvam " + says):
        sarvam_check(handler, lambda sarvam: preflight.check_voice(sarvam, lang))


def test_voice_check_tells_empty_audio_from_a_refusal():
    with pytest.raises(preflight.CheckFailed, match="returned no audio for"):
        sarvam_check(lambda request: httpx.Response(200, content=b""),
                     lambda sarvam: preflight.check_voice(sarvam, "hi"))


@pytest.mark.parametrize("tts_status, stt, says", [
    (403, None, "Sarvam refused the key"),
    (429, None, "rate limit"),
    (200, httpx.Response(401, json={}), "speech-to-text: Sarvam refused the key"),
    (200, httpx.Response(200, json={"transcript": "  ", "language_code": "hi-IN"}), "heard no words"),
    (200, httpx.Response(200, json={"transcript": "123 ...", "language_code": "hi-IN"}), "heard no words"),
])
def test_voice_check_names_what_failed(tts_status, stt, says):
    def handler(request):
        if request.url.path == "/text-to-speech/stream":
            return httpx.Response(tts_status, content=voice_for_codec(request))
        return stt

    with pytest.raises(preflight.CheckFailed, match=says):
        sarvam_check(handler, lambda sarvam: preflight.check_voice(sarvam, "hi"))


def test_realtime_check(monkeypatch):
    class Speech:
        def __init__(self, outcome):
            self.outcome = outcome

        async def realtime(self, params):
            assert params["model"] == "saaras:v4" and params["language_code"] == "auto"
            if isinstance(self.outcome, Exception):
                raise self.outcome
            conn = FakeRealtime({})
            for event in self.outcome:
                conn.events_out.put_nowait(event)
            return conn

    async def check(outcome):
        return await preflight.check_realtime(Speech(outcome), wait=0.2)

    assert run(check([])).startswith("connected in")
    with pytest.raises(preflight.CheckFailed, match="closed the socket right after opening"):
        run(check([None]))  # FakeRealtime's end of events: a clean close.
    with pytest.raises(preflight.CheckFailed, match="Sarvam sent an error: invalid_api_key"):
        run(check([{"event": "speech_start"}, {"event": "error", "code": "invalid_api_key"}]))
    with pytest.raises(preflight.CheckFailed, match="Sarvam sent an error: invalid_api_key"):
        run(check([{"event": "error", "code": "invalid_api_key", "is_fatal": True}]))
    with pytest.raises(preflight.CheckFailed, match="refused the key \\(403\\)"):
        run(check(InvalidStatus(WSResponse(403, "Forbidden", {}))))
    with pytest.raises(preflight.CheckFailed, match="cannot reach"):  # A proxy's 403 is not Sarvam's.
        run(check(InvalidProxyStatus(WSResponse(403, "Forbidden", {}))))
    monkeypatch.setenv("LIVE_MODE", "0")
    with pytest.raises(preflight.CheckWarning, match="LIVE_MODE=0"):
        run(check([]))
