"""Everyday NIC search: English, Hinglish, and Hindi rank the curated code first."""

import asyncio
import json
from pathlib import Path

import pytest

from app.nic import find_nic, nic_rule, nic_titles, words
from tests.conftest import calls, function_call, make_agent, say, send_turn

CATALOG = Path(__file__).resolve().parents[1] / "app" / "data" / "nic.json"

# Natural queries, not only the stored keyword. The code is the one a first-time owner needs.
CASES = [
    ("मिट्टी के बर्तन", "23931"),
    ("potter clay pots", "23931"),
    ("kumhar", "23931"),
    ("सिलाई", "14105"),
    ("tailoring", "14105"),
    ("boutique", "47711"),
    ("kirana", "47110"),
    ("general store", "47110"),
    ("सब्जी वाला", "47212"),
    ("fruit seller", "47212"),
    ("चाय की दुकान", "56302"),
    ("chai", "56302"),
    ("ढाबा", "56101"),
    ("शादियों और पार्टियों के लिए खाना बनाती हूँ", "56210"),
    ("home tiffin delivery", "56291"),
    ("मेरी टिफिन सर्विस", "56291"),
    ("ghar ka khana delivery", "56291"),
    ("I run a canteen in a factory", "56292"),
    ("स्कूल की कैंटीन का ठेका", "56292"),
    ("बेकरी", "10711"),
    ("मिठाई", "10734"),
    ("अचार", "10306"),
    ("पापड़", "10796"),
    ("घी", "10504"),
    ("दूध की दुकान", "47214"),
    ("beauty parlour", "96020"),
    ("नाई", "96020"),
    ("mobile repair", "95120"),
    ("मोबाइल दुकान", "47414"),
    ("electrician", "43211"),
    ("plumber", "43221"),
    ("बढ़ई", "31001"),
    ("welding", "25111"),
    ("tyre puncture", "45200"),
    ("बाइक रिपेयर", "45403"),
    ("cyber cafe", "63992"),
    ("xerox", "82191"),
    ("प्रिंटिंग", "18112"),
    ("ट्यूशन", "85491"),
    ("coaching", "85491"),
    ("yoga", "85410"),
    ("gym", "93110"),
    ("फोटोग्राफी", "74201"),
    ("tent house", "77291"),
    ("event decoration", "77291"),
    ("DJ", "90009"),
    ("tempo", "49231"),
    ("taxi", "49224"),
    ("कूरियर", "53200"),
    ("धोबी", "96010"),
    ("dry cleaning", "96010"),
    ("handloom", "13121"),
    ("कढ़ाई", "13991"),
    ("सुनार", "32111"),
    ("अगरबत्ती", "20238"),
    ("मोमबत्ती", "32909"),
    ("साबुन", "20231"),
    ("हस्तशिल्प", "32909"),
    ("shoe making", "15201"),
    ("मोची", "95230"),
    ("चक्की", "10611"),
    ("तेल मिल", "10402"),
    ("चावल मिल", "10612"),
    ("poultry-feed", "10802"),
    ("सॉफ्टवेयर", "62011"),
    ("वेब डिजाइन", "62012"),
    ("डिजिटल मार्केटिंग", "73100"),
    ("chartered accountant", "69201"),
    ("रियल एस्टेट", "68200"),
    ("ट्रैवल एजेंट", "79110"),
    ("इंटीरियर डिजाइन", "74102"),
    ("ठेकेदार", "41001"),
    ("पेंटर", "43303"),
    ("एसी रिपेयर", "95221"),
    ("कंप्यूटर रिपेयर", "95111"),
    ("knives manufacturing", "25931"),
    ("bicycle manufacturing", "30921"),
]


def _search(query: str) -> list[dict]:
    return json.loads(asyncio.run(find_nic(query)))


@pytest.mark.parametrize("query,code", CASES)
def test_common_query_ranks_expected_code_first(query, code):
    hits = _search(query)
    assert hits, query
    assert hits[0]["code"] == code


@pytest.mark.parametrize(("query", "code"), [
    ("कल्याण में शादियों और पार्टियों के लिए खाना बनाती हूँ।", "56210"),
    ("home tiffin delivery", "56291"),
    ("मेरी टिफिन सर्विस", "56291"),
    ("I run a school canteen", "56292"),
])
def test_food_nic_search_on_provider_path(ws_client, query, code):
    agent, responses = make_agent(calls(function_call("find_nic", query=query)), say("I checked the catalog."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text=query)
    lookup = responses.calls[1]
    hits = json.loads(lookup["input"][-1]["output"])
    assert "56291 for regular daily meals or tiffin delivery" in lookup["instructions"]
    assert hits[0] == {"code": code, "title": nic_titles()[code], "activity_hint": "Services"}


@pytest.mark.parametrize("query", ["delivery", "home widget delivery", "manufacturing"])
def test_weak_title_overlap_returns_no_matches(query):
    assert _search(query) == []


def test_devanagari_and_short_business_words_stay_in_the_query():
    assert {"मिट्टी", "बर्तन"} <= words("मिट्टी के बर्तन")
    assert "के" not in words("मिट्टी के बर्तन")
    assert "मेरी" not in words("मेरी टिफिन सर्विस")
    assert "घी" in words("घी")
    assert "dj" in words("DJ")
    assert "ca" in words("CA")


def test_catalog_matches_official_titles_and_udyam_notes():
    entries = json.loads(CATALOG.read_text(encoding="utf-8"))
    titles = nic_titles()
    assert len(entries) >= 110
    codes = [entry["code"] for entry in entries]
    assert codes == list(dict.fromkeys(codes))

    async def run():
        for entry in entries:
            code = entry["code"]
            assert code in titles
            assert entry["title"] == titles[code]
            assert entry["activity"] in ("Manufacturing", "Services")
            if entry["activity"] == "Manufacturing":
                assert 10 <= int(code[:2]) <= 32
            hits = json.loads(await find_nic(code))
            assert hits[0]["code"] == code
            assert hits[0]["title"] == entry["title"]
            assert hits[0]["activity_hint"] == entry["activity"]
            rule = nic_rule(code)
            assert rule != "excluded"
            if rule == "trade":
                assert hits[0]["note"].startswith("trade:")
            else:
                assert "note" not in hits[0]

    asyncio.run(run())


def test_excluded_codes_carry_their_note():
    assert _search("01111")[0]["note"] == "excluded: not covered by Udyam"
    assert "note" not in _search("01462")[0]
    trade = _search("47110")[0]
    assert trade["code"] == "47110"
    assert trade["activity_hint"] == "Services"
    assert trade["note"] == "trade: Udyam benefits limited to priority sector lending"


def test_every_keyword_ranks_its_own_code_first():
    entries = json.loads(CATALOG.read_text(encoding="utf-8"))

    async def run():
        for entry in entries:
            for keyword in entry["keywords"]:
                hits = json.loads(await find_nic(keyword))
                assert hits and hits[0]["code"] == entry["code"], keyword

    asyncio.run(run())
