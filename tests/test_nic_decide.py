"""Weighing find_nic's codes with a decision model (OpenAI gpt-6-luna or Sarvam sarvam-prism): the request each
provider gets, clear and close picks, excluded codes, every failure falling back to the plain list, and wiring."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.agent import SARVAM_BASE_URL, Agent, LLMConfig
from app.nic import find_nic, nic_titles
from app.nic_decide import CLEAR_MARGIN, NicDecider, nic_decider
from app.session import Session
from app.tools import ToolRunner
from tests.conftest import FakeResponses, calls, function_call, say, send_turn

CODES = ["56291", "56210", "56292"]  # Tiffin, event catering, contract canteen.
QUERY = "cooks food for weddings and daily tiffin"


async def search(_query):
    return list(CODES)


def sarvam_answer(probs: dict) -> dict:
    best = max(probs, key=probs.get)
    return {"model": "sarvam-prism", "answers": {"nic": {
        "type": "choice", "choice": best, "confidence": 0.5, "probabilities": probs}},
        "usage": {"input_tokens": 100, "output_tokens": 0}}


def openai_answer(probs: dict) -> dict:
    best = max(probs, key=probs.get)
    return {"model": "gpt-6-luna", "answers": [{
        "type": "choice", "name": "nic", "choice": best, "confidence": 0.5,
        "probabilities": [{"value": code, "probability": p} for code, p in probs.items()]}],
        "usage": {"input_tokens": 100, "output_tokens": 0}}


def decider(provider: str, reply, seen: list):
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        result = reply(json.loads(request.content))
        return result if isinstance(result, httpx.Response) else httpx.Response(200, json=result)
    return NicDecider(provider, "key-1", transport=httpx.MockTransport(handle))


def run(query=QUERY, decide=None, find=search):
    return json.loads(asyncio.run(find_nic(query, find, decide)))


def test_sarvam_gets_the_eligible_codes_and_a_clear_leader_is_saved():
    seen = []
    result = run(decide=decider("sarvam", lambda _: sarvam_answer({"56291": 0.85, "56210": 0.1, "56292": 0.05}),
                                seen))
    [request] = seen
    assert str(request.url) == "https://api.sarvam.ai/v2/systemone"
    assert request.headers["api-subscription-key"] == "key-1" and "authorization" not in request.headers
    body = json.loads(request.content)
    assert body["model"] == "sarvam-prism" and body["state"] == f"The owner's work: {QUERY}"
    question = body["questions"]["nic"]
    assert question["type"] == "choice" and list(question["criteria"]) == CODES
    assert question["criteria"]["56291"].startswith(nic_titles()["56291"])
    assert result["decision"] == "clear" and result["best"] == "56291" and "56291" in result["note"]
    assert [match["code"] for match in result["matches"]] == ["56291", "56210", "56292"]
    assert result["matches"][0]["fit"] == 0.85 and result["matches"][0]["title"] == nic_titles()["56291"]


def test_openai_gets_choices_and_close_codes_ask_one_question():
    seen = []
    result = run(decide=decider("openai", lambda _: openai_answer({"56291": 0.30, "56210": 0.55, "56292": 0.15}),
                                seen))
    [request] = seen
    assert str(request.url) == "https://api.openai.com/v1/decisions"
    assert request.headers["authorization"] == "Bearer key-1"
    body = json.loads(request.content)
    assert body["model"] == "gpt-6-luna" and body["input"] == f"The owner's work: {QUERY}"
    [question] = body["questions"]
    assert question["name"] == "nic" and [choice["value"] for choice in question["choices"]] == CODES
    assert result["decision"] == "close" and result["close"] == ["56210", "56291"]
    assert "56210" in result["note"] and "56291" in result["note"] and "ask one plain question" in result["note"]
    assert [match["code"] for match in result["matches"]] == ["56210", "56291", "56292"]


def test_the_margin_decides_clear_or_close():
    def with_lead(lead):
        low = (1 - lead) / 2 - 0.01
        probs = {"56291": low + lead, "56210": low, "56292": 1 - 2 * low - lead}
        return run(decide=decider("sarvam", lambda _: sarvam_answer(probs), []))["decision"]

    assert with_lead(CLEAR_MARGIN + 0.01) == "clear"
    assert with_lead(CLEAR_MARGIN - 0.05) == "close"


def test_excluded_codes_are_never_options_and_rank_last():
    async def with_excluded(_query):
        return ["01111", "56291", "56210"]

    seen = []
    result = run(decide=decider("sarvam", lambda _: sarvam_answer({"56291": 0.2, "56210": 0.8}), seen),
                 find=with_excluded)
    assert list(json.loads(seen[0].content)["questions"]["nic"]["criteria"]) == ["56291", "56210"]
    assert [match["code"] for match in result["matches"]] == ["56210", "56291", "01111"]
    assert "fit" not in result["matches"][-1] and result["matches"][-1]["note"].startswith("excluded")


def test_with_one_eligible_code_nothing_is_asked():
    async def one(_query):
        return ["01111", "56291"]

    seen = []
    result = run(decide=decider("sarvam", lambda _: sarvam_answer({"56291": 1.0}), seen), find=one)
    assert seen == [] and isinstance(result, list) and [match["code"] for match in result] == ["01111", "56291"]


BAD = {
    "server error": lambda _: httpx.Response(500, json={"error": {"code": "internal_server_error"}}),
    "not json": lambda _: httpx.Response(200, text="oops"),
    "a code missing": lambda _: sarvam_answer({"56291": 0.9, "56210": 0.1}),
    "an extra code": lambda _: sarvam_answer({"56291": 0.5, "56210": 0.2, "56292": 0.2, "47110": 0.1}),
    "out of range": lambda _: sarvam_answer({"56291": 1.5, "56210": 0.1, "56292": 0.1}),
    "not a number": lambda _: sarvam_answer({"56291": "high", "56210": 0.1, "56292": 0.1}),
    "a refusal": lambda _: {"answers": {"nic": {"type": "refusal"}}},
}


@pytest.mark.parametrize("case", BAD)
def test_a_failed_decision_returns_the_plain_list(case):
    assert run(decide=decider("sarvam", BAD[case], [])) == run()


def test_openai_refusal_and_slow_answers_return_the_plain_list(monkeypatch):
    refused = decider("openai", lambda _: {"answers": [{"type": "refusal", "name": "nic"}]}, [])
    assert run(decide=refused) == run()

    async def slow(_query, _options):
        await asyncio.sleep(1)

    monkeypatch.setattr("app.nic_decide.TIMEOUT_S", 0.01)
    assert run(decide=slow) == run()


def test_digits_still_browse_without_a_decision():
    seen = []
    decide = decider("sarvam", lambda _: sarvam_answer({}), seen)
    assert run("5621", decide) == run("5621") and run("56210", decide)[0]["code"] == "56210"
    assert seen == []


def test_the_runner_remembers_weighed_codes_so_they_can_be_saved():
    async def go():
        session, events = Session(), []

        async def send(event):
            events.append(event)

        decide = decider("sarvam", lambda _: sarvam_answer({"56291": 0.9, "56210": 0.05, "56292": 0.05}), [])
        runner = ToolRunner(session, send, nic_search=search, nic_decide=decide)
        result = json.loads(await runner.run("find_nic", {"query": QUERY}))
        assert result["best"] == "56291" and session.nic_suggested == set(CODES)
        assert "confirmed and filled" in await runner.run("save_field", {"name": "nic_code", "value": "56291"})

    asyncio.run(go())


@pytest.mark.parametrize("setting, provider, key", [
    ("", "sarvam", "conv-key"), ("auto", "sarvam", "conv-key"), ("openai", "openai", "openai-env"),
    ("sarvam", "sarvam", "sarvam-env"), ("off", None, None),
])
def test_nic_decider_follows_the_setting(monkeypatch, setting, provider, key):
    monkeypatch.setenv("NIC_DECIDER", setting)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-env")
    monkeypatch.setenv("SARVAM_API_KEY", "sarvam-env")
    made = nic_decider("sarvam", "conv-key")
    assert (made and (made.provider, made.key)) == ((provider, key) if provider else None)


def test_nic_decider_needs_a_key(monkeypatch):
    monkeypatch.setenv("NIC_DECIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert nic_decider("sarvam", "s") is None
    monkeypatch.setenv("NIC_DECIDER", "auto")
    assert nic_decider("", "") is None


def test_each_backend_decides_on_its_own_provider(monkeypatch):
    monkeypatch.setenv("NIC_DECIDER", "auto")
    openai_cfg = LLMConfig("openai", "o", None, "gpt-6-luna", "low", None)
    sarvam_cfg = LLMConfig("sarvam", "s", SARVAM_BASE_URL, "glm5.3-flash", "low", 4096)
    agent = Agent(SimpleNamespace(), config=openai_cfg, fallback=(SimpleNamespace(), sarvam_cfg))
    assert [(b.nic_decide.provider, b.nic_decide.key) for b in agent.backends] == [("openai", "o"), ("sarvam", "s")]
    assert Agent(None, config=openai_cfg).backends[0].nic_decide is None


def test_the_model_reads_the_weighed_result(ws_client):
    responses = FakeResponses(calls(function_call("find_nic", query=QUERY)), say("Tiffin or weddings?"))
    agent = Agent(SimpleNamespace(responses=responses))
    agent.nic_search = search
    agent.backends[0].nic_decide = decider(
        "sarvam", lambda _: sarvam_answer({"56291": 0.45, "56210": 0.4, "56292": 0.15}), [])
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text="shaadi ka khana aur roz ka tiffin")
    result = json.loads(responses.calls[1]["input"][-1]["output"])
    assert result["decision"] == "close" and result["close"] == ["56291", "56210"]
