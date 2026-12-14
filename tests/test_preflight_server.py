"""scripts/preflight.py's server checks, against the real app on a real port (tests/conftest.py live_server), and
the command line: the URL or shared link, and which addresses go without a proxy."""

import asyncio
import os
from types import SimpleNamespace

import httpx
import pytest
from openai import OpenAIError

from app.agent import Agent
from app.browser_portal import BrowserHost
from app.main import app
from app.session import Session
from tests.conftest import make_agent, say
from tests.test_preflight import KEY, SARVAM_KEY, clean_env, preflight, run  # noqa: F401  (clean_env: autouse)
from tests.test_speech import FakeRealtime

import preflight_server  # noqa: E402  (tests.test_preflight loaded the script, which put scripts/ on sys.path)


class StageSpeech:
    """Sarvam's place in the server: TTS returns audio, and a realtime socket that opens."""

    def __init__(self, events=()):
        self.events = list(events)

    async def tts(self, text, lang, codec="mp3"):
        return b"OggS" + text.encode()

    async def realtime(self, params):
        conn = FakeRealtime({})
        for event in self.events:
            conn.events_out.put_nowait(event)
        return conn


def results_of(url, lang="en", turn=True, timeout=20):
    return {r.name: r for r in run(preflight.check_websocket(url, lang, turn=turn, timeout=timeout))}


def test_server_down_says_how_to_start_it():
    async def go():
        async with httpx.AsyncClient() as http:
            return await preflight.check_server(http, "http://127.0.0.1:9", {})

    with pytest.raises(preflight.CheckFailed, match="uvicorn app.main:app"):
        run(go())


def test_server_settings_must_match_the_keys_here(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    same = {"llm": True, "sarvam": True, "live": True, "provider": "openai", "model": "gpt-6-luna",
            "portal": "iframe", "official": False}
    assert "hands-free on" in run(preflight.compare_config(same))
    with pytest.raises(preflight.CheckFailed, match="no model key, it has no Sarvam key, hands-free is off"):
        run(preflight.compare_config({**same, "llm": False, "sarvam": False, "live": False}))
    with pytest.raises(preflight.CheckWarning, match="model 'gpt-5'"):
        run(preflight.compare_config({**same, "model": "gpt-5"}))


def test_server_settings_must_match_the_portal_here(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setenv("PORTAL_MODE", "browser")
    server = {"llm": True, "sarvam": True, "live": True, "provider": "openai", "model": "gpt-6-luna",
              "portal": "iframe", "official": False}
    with pytest.raises(preflight.CheckFailed, match="portal runs in 'iframe' mode \\(here 'browser'\\)"):
        run(preflight.compare_config(server))
    monkeypatch.setenv("PORTAL_TARGET", "official")
    with pytest.raises(preflight.CheckFailed, match="fills the practice form \\(here the official site\\)"):
        run(preflight.compare_config({**server, "portal": "browser"}))


def test_a_server_in_browser_mode_over_an_iframe_env_only_warns(monkeypatch):
    # PORTAL_MODE=browser in the server's own environment overrides an .env that says iframe.
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    server = {"llm": True, "sarvam": True, "live": True, "provider": "openai", "model": "gpt-6-luna",
              "portal": "browser", "official": False}
    # The browser server still on the practice form, though PORTAL_TARGET=official here asks for the real one.
    with pytest.raises(preflight.CheckFailed, match="fills the practice form \\(here the official site\\).*Also, "
                                                    "the portal runs in 'browser' mode"):
        run(preflight.compare_config(server))
    monkeypatch.setenv("PORTAL_TARGET", "practice")
    with pytest.raises(preflight.CheckWarning, match="^the portal runs in 'browser' mode \\(here 'iframe'\\): the "
                                                     "server's own environment"):
        run(preflight.compare_config(server))
    monkeypatch.setenv("PORTAL_TARGET", "official")
    # PORTAL_TARGET=official here too: the server on the official site is what this .env asks for, and says so.
    with pytest.raises(preflight.CheckWarning, match="'browser' mode \\(here 'iframe'\\): .*The checks below follow"
                                                     " the server. Also, it fills the official site at "
                                                     "udyamregistration.gov.in, and Demo is off"):
        run(preflight.compare_config({**server, "official": True}))
    with pytest.raises(preflight.CheckWarning, match="model 'gpt-5'.*after editing .env. Also, the portal runs in "
                                                     "'browser' mode .*: the server's own environment"):
        run(preflight.compare_config({**server, "official": True, "model": "gpt-5"}))


def test_a_matching_server_on_the_official_site_says_so(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setenv("PORTAL_TARGET", "official")
    server = {"llm": True, "sarvam": True, "live": True, "provider": "openai", "model": "gpt-6-luna",
              "portal": "browser", "official": True}
    assert run(preflight.compare_config(server)).endswith("portal browser, the official site (Demo off)")


def test_a_server_still_on_the_official_site_fails(monkeypatch):
    # .env went back to the practice form but the server was not restarted: it would type into the real site.
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setenv("PORTAL_MODE", "browser")
    server = {"llm": True, "sarvam": True, "live": True, "provider": "openai", "model": "gpt-6-luna",
              "portal": "browser", "official": True}
    with pytest.raises(preflight.CheckFailed, match="fills the official site \\(here PORTAL_TARGET is practice\\)"):
        run(preflight.compare_config(server))
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    with pytest.raises(preflight.CheckFailed, match="official site.*after editing .env. Also, the portal runs in"):
        run(preflight.compare_config(server))
    # A failure for another reason still says that the server types into the real form.
    monkeypatch.setenv("PORTAL_TARGET", "official")
    with pytest.raises(preflight.CheckFailed, match="no Sarvam key.*Also, it fills the official site at "
                                                    "udyamregistration.gov.in, and Demo is off"):
        run(preflight.compare_config({**server, "sarvam": False}))


def test_a_server_without_keys_fails_the_conversation(live_server):
    config = {}

    async def pages():
        async with httpx.AsyncClient(trust_env=False) as http:
            return await preflight.check_server(http, live_server, config)

    assert "practice form" in run(pages())
    assert config["llm"] is False
    results = results_of(live_server)
    assert results["WebSocket"].status == preflight.PASS
    assert results["Server conversation"].status == preflight.FAIL
    assert "Server hands-free" not in results


def test_a_ready_server_replies_with_audio_and_opens_hands_free(live_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)  # The server reads its settings from the environment.
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setenv("ACCESS_CODE", "stage-code-42")
    agent, responses = make_agent(say("ನಮಸ್ಕಾರ! ನಿಮ್ಮ ವ್ಯಾಪಾರದ ಬಗ್ಗೆ ಹೇಳಿ. ನಾನು ಫಾರ್ಮ್ ತುಂಬಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ."))
    monkeypatch.setitem(app.state._state, "assistant", agent)
    monkeypatch.setitem(app.state._state, "sarvam", StageSpeech())
    results = results_of(live_server, "kn")
    assert results["WebSocket"].detail == "connected with the access code"
    assert results["Server hands-free"].status == preflight.PASS, results["Server hands-free"]
    conversation = results["Server conversation"]
    assert conversation.status == preflight.PASS, conversation
    assert "replied in kn" in conversation.detail and "first audio" in conversation.detail
    assert responses.calls[0]["input"][-1]["content"].endswith(preflight.SAMPLES["kn"])


def test_a_reply_in_another_language_than_asked_is_a_warning(live_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    agent, _ = make_agent(say("Hello! Tell me about your business."))
    monkeypatch.setitem(app.state._state, "assistant", agent)
    monkeypatch.setattr(preflight_server, "turn_text", lambda lang: preflight.TURN_TEXT)  # English, asked for ta.
    conversation = results_of(live_server, "ta")["Server conversation"]
    assert conversation.status == preflight.WARN, conversation
    assert "replied in en" in conversation.detail and conversation.detail.endswith("not in ta")


@pytest.mark.parametrize("lang", sorted(preflight.SAMPLES))
def test_the_conversation_message_keeps_the_server_in_each_language(lang):
    session = Session()
    session.lang = lang
    assert session.hear_owner(preflight_server.turn_text(lang)) == lang


def test_a_server_whose_reply_has_no_audio_fails(live_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)

    class Mute(StageSpeech):
        async def tts(self, text, lang, codec="mp3"):
            raise httpx.ConnectError("Sarvam unreachable")

    agent, _ = make_agent(say("Namaste! Aapka kaam kya hai, bataiye?"))
    monkeypatch.setitem(app.state._state, "assistant", agent)
    monkeypatch.setitem(app.state._state, "sarvam", Mute())
    results = results_of(live_server, "hi", timeout=10)
    assert results["Server conversation"].status == preflight.FAIL
    assert "no Sarvam audio" in results["Server conversation"].detail


def test_a_server_whose_model_call_fails_reports_the_servers_error(live_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)  # Set here, but the server's own call fails (a stale key, say).

    class Refusing:
        async def create(self, **kwargs):
            raise OpenAIError("401 Incorrect API key")

    monkeypatch.setitem(app.state._state, "assistant", Agent(SimpleNamespace(responses=Refusing())))
    results = results_of(live_server, timeout=10)
    assert results["Server conversation"].status == preflight.FAIL
    assert "The AI couldn't reply" in results["Server conversation"].detail


def test_a_server_whose_model_gives_no_answer_fails(live_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    agent, _ = make_agent(say(""), say(""))  # Reasoning only, say: the app says it couldn't finish.
    monkeypatch.setitem(app.state._state, "assistant", agent)
    conversation = results_of(live_server, timeout=10)["Server conversation"]
    assert conversation.status == preflight.FAIL, conversation
    assert "gave no answer" in conversation.detail


def test_a_server_that_never_replies_names_what_never_came(live_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)

    class Silent:
        async def create(self, **kwargs):
            await asyncio.sleep(30)

    monkeypatch.setitem(app.state._state, "assistant", Agent(SimpleNamespace(responses=Silent())))
    conversation = results_of(live_server, timeout=1)["Server conversation"]
    assert conversation.status == preflight.FAIL
    assert conversation.detail == "no reply from the server in 1s"


def test_hands_free_that_sarvam_drops_before_the_stop_fails(live_server, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    monkeypatch.setattr(preflight_server, "HANDS_FREE_WAIT", 0)  # Stop at once: the drop comes before its answer.
    speech = StageSpeech([{"event": "error", "code": "invalid_api_key", "is_fatal": True}])
    monkeypatch.setitem(app.state._state, "sarvam", speech)
    hands_free = results_of(live_server, turn=False, timeout=10)["Server hands-free"]
    assert hands_free.status == preflight.FAIL and "then stopped (ended)" in hands_free.detail


def test_hands_free_that_sarvam_closes_at_once_fails(live_server, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", SARVAM_KEY)
    speech = StageSpeech([{"event": "error", "code": "invalid_api_key", "is_fatal": True}])
    monkeypatch.setitem(app.state._state, "sarvam", speech)
    results = results_of(live_server, turn=False, timeout=10)
    assert results["Server hands-free"].status == preflight.FAIL
    assert "then stopped (ended)" in results["Server hands-free"].detail


def test_a_wrong_access_code_is_reported(live_server, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "the-right-one")
    monkeypatch.setattr(preflight_server, "access_code", lambda: "a-wrong-one")
    results = results_of(live_server, timeout=10)
    assert results["WebSocket"].status == preflight.FAIL
    assert "valid access code" in results["WebSocket"].detail


def test_the_shared_link_works_as_the_url_and_its_code_is_never_printed(live_server, monkeypatch, tmp_path, capsys):
    assert preflight.server_url(" http://10.0.0.7:3000/?code=stage-code-42 ") == ("http://10.0.0.7:3000",
                                                                                "stage-code-42")
    assert preflight.server_url("http://localhost:3000/") == ("http://localhost:3000", "")
    assert preflight.server_url("192.168.1.5:3000") == ("http://192.168.1.5:3000", "")  # As people copy it.
    monkeypatch.setenv("ACCESS_CODE", "stage-code-42")  # The server's gate.
    monkeypatch.setattr(preflight_server, "access_code", lambda: "")  # The check knows it only from the link.
    code = preflight.main(["--url", f"{live_server}/?code=stage-code-42", "--no-turn",
                           "--env-file", str(tmp_path / "none.env")])
    out = capsys.readouterr().out
    assert code == 1  # No keys here.
    assert "PASS  Server: " in out and "PASS  WebSocket: connected with the access code" in out
    assert "stage-code-42" not in out


@pytest.mark.parametrize("url, local", [
    ("http://localhost:3000", True), ("http://127.0.0.1:3000", True), ("http://192.168.1.5:3000", True),
    ("http://10.0.0.7:3000", True), ("http://172.20.1.2:3000", True), ("http://[fe80::1]:3000", True),
    ("http://laptop.local:3000", True), ("http://laptop:3000", True), ("http://100.101.102.103:3000", True),
    ("https://saathi.example.com", False), ("http://8.8.8.8:3000", False),
])
def test_the_local_network_is_reached_without_a_proxy(url, local):
    assert preflight.is_local(url) is local


def test_a_wait_that_runs_out_names_what_never_came():
    class Silent:
        async def recv(self):
            await asyncio.sleep(10)

    with pytest.raises(preflight.CheckFailed, match="no word on the browser portal from the server in 0s"):
        run(preflight_server.Conversation(Silent()).wait_for(lambda m: True, 0.2, what="word on the browser portal"))
    with pytest.raises(TimeoutError):  # With nothing named, the caller decides (the trailing-error wait).
        run(preflight_server.Conversation(Silent()).wait_for(lambda m: True, 0.2))


def browser_results(live_server, monkeypatch):
    monkeypatch.setenv("PORTAL_MODE", "browser")
    return results_of(live_server, turn=False, timeout=60)


def test_browser_mode_without_chromium_fails_the_portal_check(live_server, monkeypatch):
    monkeypatch.setenv("PORTAL_CHROMIUM", "/nonexistent/chromium")
    monkeypatch.setitem(app.state._state, "browser", BrowserHost())  # Its launch fails, so it holds nothing to close.
    results = browser_results(live_server, monkeypatch)
    assert results["Browser portal"].status == preflight.FAIL
    assert "Chromium did not start" in results["Browser portal"].detail


def test_browser_mode_with_chromium_shows_the_form(live_server, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def has_chromium():
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                return f"No Chromium: {type(exc).__name__}"
            await browser.close()

    if reason := run(has_chromium()):
        pytest.skip(reason)
    # A TestClient elsewhere in the run shares this app: its shutdown closes the host its own startup made, which
    # the live server would then reuse. Give the server a host of its own for this check.
    monkeypatch.setitem(app.state._state, "browser", BrowserHost())
    results = browser_results(live_server, monkeypatch)  # The server's own Chromium host.
    assert results["Browser portal"].status == preflight.PASS, results["Browser portal"]
    assert "Chromium is showing the form" in results["Browser portal"].detail
