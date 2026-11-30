"""The conversation can run on Sarvam Token Factory (GLM, DeepSeek) as well as OpenAI: provider choice,
the request it sends, and GLM's nested stream items."""

import asyncio
from types import SimpleNamespace

import pytest

from app import main
from app.agent import Agent
from app.llm import SARVAM_BASE_URL, llm_config
from app.session import Session
from app.stream import Voice
from tests.conftest import FakeStream, say

KEYS = ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL", "OPENAI_REASONING", "LLM_PROVIDER", "LLM_MODEL",
        "LLM_REASONING", "LLM_BASE_URL", "LLM_MAX_OUTPUT_TOKENS")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(("env", "provider", "model", "base"), [
    ({}, "", "gpt-6-luna", None),
    ({"OPENAI_API_KEY": "o"}, "openai", "gpt-6-luna", None),
    ({"SARVAM_API_KEY": "s"}, "sarvam", "glm5.3-flash", SARVAM_BASE_URL),
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s"}, "openai", "gpt-6-luna", None),
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s", "LLM_PROVIDER": "sarvam"}, "sarvam", "glm5.3-flash", SARVAM_BASE_URL),
    ({"SARVAM_API_KEY": "s", "LLM_MODEL": "deepseekv4.1-flash-1017"}, "sarvam", "deepseekv4.1-flash-1017", SARVAM_BASE_URL),
    ({"SARVAM_API_KEY": "s", "LLM_PROVIDER": "openai"}, "", "gpt-6-luna", None),
    ({"SARVAM_API_KEY": "s", "OPENAI_MODEL": "gpt-6-luna-mini"}, "sarvam", "glm5.3-flash", SARVAM_BASE_URL),
])
def test_provider_follows_the_keys(monkeypatch, env, provider, model, base):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    config = llm_config()
    assert (config.provider, config.model, config.base_url) == (provider, model, base)
    assert config.ready == bool(provider)
    if provider == "sarvam":
        assert config.api_key == "s" and config.max_output_tokens == 4096
    elif provider == "openai":
        assert config.api_key == "o" and config.max_output_tokens is None


@pytest.mark.parametrize(("model", "asked", "sent"), [
    ("glm5.3-flash", "low", "low"), ("glm5.3", "max", "high"), ("glm5.3", "none", "low"),
    ("deepseekv4.1-flash-1017", "none", "none"), ("deepseekv4.1-flash-1017", "medium", "high"),
    ("deepseekv4.1-flash-1017", "minimal", "low"),
])
def test_reasoning_effort_is_one_token_factory_accepts(monkeypatch, model, asked, sent):
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    monkeypatch.setenv("LLM_MODEL", model)
    monkeypatch.setenv("LLM_REASONING", asked)
    assert llm_config().reasoning == sent


def test_one_sarvam_key_runs_the_whole_app(ws_client, monkeypatch):
    made = {}

    class FakeClient:
        def __init__(self, **kwargs):
            made.update(kwargs)
            self.responses = SimpleNamespace()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setenv("SARVAM_API_KEY", "sk-test")
    monkeypatch.setattr(main, "AsyncOpenAI", FakeClient)
    with ws_client() as client:
        config = client.get("/api/config").json()
        agent = main.app.state.assistant
    assert made["base_url"] == SARVAM_BASE_URL and made["api_key"] == "sk-test"
    assert config["llm"] is True and config["provider"] == "sarvam" and config["model"] == "glm5.3-flash"
    assert agent.model == "glm5.3-flash" and agent.max_output_tokens == 4096


def test_token_factory_request_caps_output_and_keeps_the_tools(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    monkeypatch.setenv("LLM_MODEL", "deepseekv4.1-flash-1017")
    calls = []

    class Responses:
        async def create(self, **kwargs):
            calls.append(kwargs)
            return say("ठीक है।")

    agent = Agent(SimpleNamespace(responses=Responses()), stream=False)
    session = Session()

    async def send(event):
        pass

    asyncio.run(agent.turn(session, send, "namaste", owner_text=True))
    request = calls[0]
    assert request["model"] == "deepseekv4.1-flash-1017" and request["max_output_tokens"] == 4096
    assert request["store"] is False and request["reasoning"] == {"effort": "low"}
    assert all("name" in tool and "function" not in tool for tool in request["tools"])  # Flat tools only.


def test_nested_stream_items_speak_only_the_message(monkeypatch):
    """GLM can open a tool call inside a message; the message's later deltas are still spoken."""
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    text = "आपका business क्या है? बताइए, मैं form में भर दूँगा।"
    message = SimpleNamespace(type="message", id="msg_1", content=[SimpleNamespace(type="output_text", text=text)])
    final = SimpleNamespace(output=[message], output_text=text)
    events = [
        SimpleNamespace(type="response.output_item.added", item=SimpleNamespace(type="reasoning", id="rs_1")),
        SimpleNamespace(type="response.reasoning_text.delta", item_id="rs_1", delta="thinking..."),
        SimpleNamespace(type="response.output_item.added", item=message),
        SimpleNamespace(type="response.output_text.delta", item_id="msg_1", delta=text[:10]),
        SimpleNamespace(type="response.output_item.added", item=SimpleNamespace(type="function_call", id="fc_1")),
        SimpleNamespace(type="response.output_text.delta", item_id="msg_1", delta=text[10:]),
        SimpleNamespace(type="response.completed", response=final),
    ]

    class Responses:
        async def create(self, **kwargs):
            return FakeStream(events)

    sent = []

    async def send(event):
        sent.append(event)

    async def go():
        session = Session()
        voice = Voice(send, session, None, live=True)
        return await Agent(SimpleNamespace(responses=Responses())).turn(session, send, "hi", owner_text=True, voice=voice)

    said, _ = asyncio.run(go())
    deltas = "".join(event["text"] for event in sent if event["type"] == "assistant_delta")
    assert said == text and deltas.strip() == text and "thinking" not in deltas
