"""find_nic: embedding search over the whole NIC list, the guard on what it sends, and browsing by digits."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agent import Agent
from app.nic import NicError, NicSearch, find_nic, nic_documents, nic_names, nic_titles
from app.session import Session
from app.tools import ToolRunner
from tests.conftest import FakeResponses, calls, function_call, say, send_turn

# ------------------------------------------------------------------------------------------------------------
# find_nic: embedding search over the whole NIC list; only known codes come back; browsing when it cannot.

def _find(query: str, search=None) -> list[dict]:
    return json.loads(asyncio.run(find_nic(query, search)))


def _fake_embeddings():
    """Two-word meaning space: how much a text is about tiffin, and about kirana."""
    def vector(text):
        text = text.lower()
        return [float("tiffin" in text), float("kirana" in text), 0.001]

    async def create(**request):
        create.requests.append(request)
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=vector(text))
                                     for i, text in enumerate(request["input"])])
    create.requests = []
    return SimpleNamespace(embeddings=SimpleNamespace(create=create)), create.requests


def test_the_search_returns_the_nearest_ten_and_embeds_the_list_once():
    client, requests = _fake_embeddings()
    search = NicSearch(client, "embed-model")

    async def go():
        return await find_nic("daily tiffin delivery from home", search), await find_nic("kirana shop", search)

    tiffin, kirana = (json.loads(result) for result in asyncio.run(go()))
    assert len(tiffin) == 10 and "tiffin" in tiffin[0]["everyday"].lower()
    assert tiffin[0]["title"] == nic_titles()[tiffin[0]["code"]] and "activity_hint" in tiffin[0]
    assert "kirana" in (kirana[0]["everyday"] + kirana[0]["title"]).lower()
    documents = [text for request in requests[:-2] for text in request["input"]]
    assert documents == list(nic_documents().values())  # Every code, once, by title and everyday names.
    assert [request["input"] for request in requests[-2:]] == [["daily tiffin delivery from home"], ["kirana shop"]]
    assert all(request["model"] == "embed-model" for request in requests)


@pytest.mark.parametrize("outcome", ["nothing", "error", "timeout", "no search"])
def test_a_search_that_fails_returns_the_divisions_to_browse(monkeypatch, outcome):
    async def search(_query):
        if outcome == "error":
            raise RuntimeError("embeddings down")
        if outcome == "timeout":
            await asyncio.sleep(1)
        return ["no code here"] if outcome == "nothing" else []

    monkeypatch.setattr("app.nic.SEARCH_TIMEOUT_S", 0.01)
    hits = _find("makes cricket bats", None if outcome == "no search" else search)
    assert hits and all(hit["level"] == "division" and len(hit["code"]) == 2 for hit in hits)
    codes = {hit["code"] for hit in hits}
    assert {"14", "47", "56"} <= codes
    assert not codes & {"02", "03", "92", "97", "98", "99"}  # Udyam covers nothing in these.


IDS = [
    "1234 5678 9012", "1234-5678-9012", "123456789012", "ABCDE1234F", "abcde 1234 f", "a/c 50100234567890",
    "otp 482913", "4829 13", "nine eight seven six five", "9876543210",
    "1,2,3,4", "otp 4,8,2,9,1,3", "1234,5678,9012", "A,B,C,D,E,1,2,3,4,F", "ABCDE 1_2_3_4 F", "1 2 3 4",
    "otp ४८२९१३", "चार आठ दो नौ", "ek do teen char", "nau, aath, saat, chhe", "one 2 three 4",
    "forty eight twenty nine thirteen", "12 and 34 and 56",
    "OTP: four eight two and nine one three", "four–eight–two–nine", "4–8–2–9–1–3", "four—eight—two—nine",
    "my otp", "aadhaar wala number", "PAN card", "pan no", "account number", "a/c", "IFSC", "आधार", "ओटीपी",
    "पांच, छह और सात, आठ", "one and two and three and four",
]


@pytest.mark.parametrize("value", IDS)
def test_find_nic_refuses_id_details_before_anything_is_sent(value):
    sent = []

    async def search(query):
        sent.append(query)
        return ["56291"]

    for query in (value, f"sells sarees {value}", f"tailoring work, aadhaar {value}"):
        with pytest.raises(NicError):
            _find(query, search)
    with pytest.raises(NicError):
        _find("makes cricket bats " + "and more " * 20, search)  # A long text is not a few words.
    assert sent == []
    for allowed in ("teaches class 10 maths at home", "sells 3 kinds of tea", "class 10 and class 12 tuition",
                    "do kaam: silai aur kadhai", "one or two cows, dairy", "2 wheeler repair, 4 wheeler wash",
                    "paan shop", "accounting and tax filing", "pin making", "mobile phone repair", "तीन पहिया रिक्शा"):
        assert _find(allowed, search)[0]["code"] == "56291", allowed
    assert _find("47110", search)[0]["code"] == "47110" and _find("14", search)  # Digits still browse.


def test_find_nic_refuses_a_known_vault_value_however_written():
    async def go():
        session = Session()
        session.vault["pan"] = "ABCDE1234F"
        sent = []

        async def search(query):
            sent.append(query)
            return ["47110"]

        runner = ToolRunner(session, lambda _event: asyncio.sleep(0), nic_search=search)
        for query in ("kirana abcde1234f", "kirana A B C D E 1 2 3 4 F"):
            assert (await runner.run("find_nic", {"query": query})).startswith("refused:")
        assert sent == []
        assert json.loads(await runner.run("find_nic", {"query": "kirana shop"}))[0]["code"] == "47110"

    asyncio.run(go())


def _counting_client(fail_at=None, shape=None):
    """Embeddings that count calls in flight; one batch can fail or come back malformed."""
    state = {"live": 0, "batches": 0, "started": asyncio.Event()}

    async def create(**request):
        state["batches"] += 1
        number, texts = state["batches"], request["input"]
        state["live"] += 1
        state["started"].set()
        try:
            await asyncio.sleep(0.01 * (number % 3))
            if number == fail_at:
                raise RuntimeError("batch failed")
            data = [SimpleNamespace(index=i, embedding=[1.0, float(i % 7), 0.5]) for i in range(len(texts))]
            if shape and number == 2:
                data = shape(data)
            return SimpleNamespace(data=data)
        finally:
            state["live"] -= 1
    return SimpleNamespace(embeddings=SimpleNamespace(create=create)), state


def test_a_failed_batch_stops_the_rest_and_the_next_search_tries_again():
    async def go():
        client, state = _counting_client(fail_at=3)
        search = NicSearch(client, "m")
        await search.warm()
        assert state["live"] == 0 and search.vectors == []  # Nothing left running, nothing cached.
        hits = json.loads(await find_nic("kirana shop", search))
        assert len(hits) == 10 and search.vectors

    asyncio.run(go())


def test_concurrent_searches_embed_the_list_once():
    async def go():
        client, state = _counting_client()
        search = NicSearch(client, "m")
        await asyncio.gather(search.warm(), find_nic("kirana shop", search), find_nic("tiffin", search))
        batches = -(-len(nic_documents()) // 64)
        assert state["batches"] == batches + 2  # The list once, then one call per query.

    asyncio.run(go())


def test_cancelling_the_warm_up_leaves_no_batch_running():
    async def go():
        client, state = _counting_client()
        search = NicSearch(client, "m")
        warming = asyncio.create_task(search.warm())
        await state["started"].wait()
        warming.cancel()
        with pytest.raises(asyncio.CancelledError):
            await warming
        assert state["live"] == 0 and search.vectors == []

    asyncio.run(go())


@pytest.mark.parametrize("shape", [
    lambda data: data[:-1],  # One vector short.
    lambda data: [SimpleNamespace(index=item.index + 1, embedding=item.embedding) for item in data],
    lambda data: data[:1] + [SimpleNamespace(index=1, embedding=[1.0, 2.0])] + data[2:],  # Another size.
    lambda data: data[:1] + [SimpleNamespace(index=1, embedding=[float("nan"), 1.0, 1.0])] + data[2:],
    lambda data: data[:1] + [SimpleNamespace(index=1, embedding=[0.0, 0.0, 0.0])] + data[2:],
])
def test_a_malformed_batch_is_refused_and_nothing_is_cached(shape):
    async def go():
        client, _state = _counting_client(shape=shape)
        search = NicSearch(client, "m")
        hits = json.loads(await find_nic("kirana shop", search))
        assert all(hit["level"] == "division" for hit in hits) and search.vectors == []

    asyncio.run(go())


def test_embeddinggemma_gets_its_search_task_prefixes():
    client, requests = _fake_embeddings()
    search = NicSearch(client, "embeddinggemma-2")
    asyncio.run(find_nic("daily tiffin delivery", search))
    documents = [text for request in requests[:-1] for text in request["input"]]
    assert all(text.startswith("title: none | text: ") for text in documents)
    assert requests[-1]["input"] == ["task: search result | query: daily tiffin delivery"]


def test_browsing_goes_division_to_class_to_code():
    classes = _find("14")
    assert classes and all(hit["level"] == "class" and hit["code"].startswith("14") for hit in classes)
    codes = _find("1410")
    assert codes and all(len(hit["code"]) == 5 and hit["code"].startswith("1410") for hit in codes)
    assert "everyday" in codes[0]
    assert "2031" in {hit["code"] for hit in _find("20")}  # Its code has no class row in MoSPI's list.
    for query in ("1", "141", "999999"):
        with pytest.raises(NicError):
            _find(query)


def test_every_code_has_everyday_names():
    assert set(nic_names()) == set(nic_titles())
    assert all(names.strip() for names in nic_names().values())


def test_excluded_codes_carry_their_note():
    assert _find("01111")[0]["note"] == "excluded: not covered by Udyam"
    assert "note" not in _find("01462")[0]
    assert _find("10711")[0]["activity_hint"] == "Manufacturing"
    assert _find("33140")[0]["activity_hint"] == "Manufacturing"  # Section C runs to division 33.


def test_nic_code_takes_up_to_three_activities_main_first():
    async def go():
        runner = ToolRunner(Session(), lambda _event: asyncio.sleep(0))
        for code in ("95120", "47414", "56210"):
            await runner.run("find_nic", {"query": code})
        title = nic_titles()["95120"]
        for value in ("95120 | 47414", f"95120 {title} | 47414 | 56210 Event catering"):
            assert "confirmed and sent to the portal" in await runner.run("save_field", {"name": "nic_code", "value": value})
        # A secondary code not returned by find_nic is also refused.
        assert (await runner.run("save_field", {"name": "nic_code", "value": "95120 | 47110"})).startswith("refused:")
        for value in ("95120 | 47414 | 56210 | 47110", "95120 | 95120", "95120 | 01111", "95120 |", "95120, 47414"):
            assert (await runner.run("save_field", {"name": "nic_code", "value": value})).startswith("refused:")

    asyncio.run(go())


def test_find_nic_on_provider_path_searches_without_a_second_model_call(ws_client):
    query = "daily tiffin delivery from home"
    responses = FakeResponses(calls(function_call("find_nic", query=query)), say("I picked tiffin service."))
    embeddings, requests = _fake_embeddings()
    agent = Agent(SimpleNamespace(responses=responses, embeddings=embeddings.embeddings))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text="ghar se tiffin deti hoon")
    assert len(responses.calls) == 2  # The assistant reads the results; no model call of its own for the lookup.
    assert requests[-1]["input"] == [query] and requests[-1]["model"] == "text-embedding-3-small"
    hits = json.loads(responses.calls[1]["input"][-1]["output"])
    assert len(hits) == 10 and "tiffin" in hits[0]["everyday"].lower()


@pytest.mark.parametrize("mode", ["down", "switched_off"])
def test_find_nic_uses_backup_embeddings_after_failover_and_model_switch(ws_client, monkeypatch, mode):
    """After failover or Test: model down, find_nic uses the backup's embeddings — zero calls to the primary."""
    from openai import APIConnectionError
    from app.agent import LLMConfig, SARVAM_BASE_URL

    class Down:
        def __init__(self):
            self.calls = []

        async def create(self, **kwargs):
            self.calls.append(kwargs)
            raise APIConnectionError(request=None, message="primary down")

    query = "daily tiffin delivery from home"
    primary_resp = Down()
    primary_emb, primary_emb_reqs = _fake_embeddings()
    backup_resp = FakeResponses(calls(function_call("find_nic", query=query)), say("Tiffin service."))
    backup_emb, backup_emb_reqs = _fake_embeddings()
    openai_cfg = LLMConfig("openai", "o", None, "gpt-6-luna", "low", None)
    sarvam_cfg = LLMConfig("sarvam", "s", SARVAM_BASE_URL, "glm5.3-flash", "low", 4096)
    agent = Agent(
        SimpleNamespace(responses=primary_resp, embeddings=primary_emb.embeddings),
        config=openai_cfg,
        fallback=(SimpleNamespace(responses=backup_resp, embeddings=backup_emb.embeddings), sarvam_cfg),
    )
    if mode == "switched_off":
        monkeypatch.setenv("TEST_SWITCHES", "1")
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        if mode == "switched_off":
            socket.send_json({"type": "test_switch", "part": "model", "on": True})
            socket.receive_json()
        send_turn(socket, "user_text", text="ghar se tiffin deti hoon")
    if mode == "switched_off":
        assert primary_resp.calls == []
    assert primary_emb_reqs == []  # Never call the failed or switched-off primary for embeddings.
    assert backup_emb_reqs and backup_emb_reqs[-1]["model"] == "embeddinggemma-2"
    assert backup_emb_reqs[-1]["input"] == [f"task: search result | query: {query}"]
    hits = json.loads(backup_resp.calls[1]["input"][-1]["output"])
    assert len(hits) == 10 and "tiffin" in hits[0]["everyday"].lower()
