"""The form: field rules, the NIC activity search, and the practice portal's fidelity to the real form."""

import asyncio
import json
import re
from pathlib import Path

import pytest

from hypothesis import given, settings, strategies as st

from app import official_portal
from app.fields import CHOICES, FIELDS, InputBox, Refused, clean_value, fill_pin_place
from app.lookup import book, find_nic, nic_rule, nic_titles, words
from app.session import VAULT_KINDS, Fact, Session
from app.tools import NO_CARD, PLANT_NEEDS, ToolRunner, classify, same_name, sections
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

# ------------------------------------------------------------------------------------------------------------
# Form field validation, NIC eligibility and classification limits.

@pytest.mark.parametrize(("name", "value", "display", "invalid"), [
    ("pin", "421301", "421301", ("021301",)),
    ("mobile", "9876543210", "9876543210", ("12345",)),
    ("email", "sunita.tiffin@example.com", "sunita.tiffin@example.com", ("a@b", "a@b..com")),
    ("pan_dob", "12/08/1986", "12/08/1986", ("31/02/1986", "1986-08-12")),
    ("start_date", "15/03/2024", "15/03/2024", ("31/02/2024",)),
    ("incorporation_date", "15/03/2024", "15/03/2024", ("15/13/2024",)),
    ("investment", "50,000", "50,000", ("-50000", "50,000.75")),
    ("workers_male", "2", "2", ("1.2",)),
    ("workers_other", "0", "0", ("-1", "two")),
    ("state", "maharashtra", "Maharashtra", ("महाराष्ट्र",)),
    ("activity", "Services", "Services", ("Trading",)),
    ("gender", "Female", "Female", ("Woman",)),
    ("itr_filed", "No", "No", ("Maybe",)),
    ("social_category", "OBC", "OBC", ("EWS",)),
    ("divyang", "Yes", "Yes", ("y",)),
    ("bank_name", "State Bank of India", "State Bank of India", ("",)),
    ("address_flat", "12", "12", ("",)),
    ("address_village", "Kalyan", "Kalyan", ("",)),
    ("address_city", "Kalyan", "Kalyan", ("",)),
    ("pan_name", "SUNITA DEVI", "SUNITA DEVI", ("",)),
])
def test_save_field_enforces_the_form_contract(name, value, display, invalid):
    async def go():
        events = []

        async def send(event):
            events.append(event)

        runner = ToolRunner(Session(), send, heard=f"It is {value}")
        for bad in invalid:
            assert (await runner.run("save_field", {"name": name, "value": bad})).startswith("refused:")
        assert not events
        await runner.run("save_field", {"name": name, "value": value})
        # "It is {value}" names the choice, including Yes and No, so it is confirmed and filled at once.
        if name in NO_CARD:
            assert events == [{"type": "field", "name": name, "status": "confirmed", "display": display},
                              {"type": "portal_fill", "name": name, "value": display}]
        else:
            assert events == [{"type": "field", "name": name, "status": "pending", "display": display}]

    asyncio.run(go())


@pytest.mark.parametrize("source", ["secure_value", "document"])
def test_aadhaar_correction_requires_a_fresh_verification(ws_client, source):
    original, replacement = "234567890124", "345678901235"
    speech = ScriptedSpeech(fields={"aadhaar": replacement})
    agent, _ = make_agent(calls(function_call("fill_portal", names=["aadhaar"])), *[say("Okay.")] * 4)
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        entered = send_turn(socket, "secure_value", kind="aadhaar", value=original)
        revision = next(e["revision"] for e in entered if e["type"] == "portal_fill")
        send_turn(socket, "portal_event", event="otp_verified", revision={"aadhaar": revision})
        if source == "document":
            rejected = send_turn(socket, source, kind="aadhaar", mime="image/jpeg", b64="aW1n")
        else:
            rejected = send_turn(socket, source, kind="aadhaar", value=replacement)
        error = socket.receive_json()
        assert error["type"] == "error" and "New conversation" in error["message"]
        assert all(event["type"] not in {"field", "portal_fill", "ai_view"} for event in rejected)
        assert replacement not in str([rejected, error])

        speech.fields = {"aadhaar": original}
        duplicate = send_turn(socket, "document", kind="aadhaar", mime="image/jpeg", b64="aW1n")
        assert all(event["type"] not in {"field", "readback"} for event in duplicate)
        send_turn(socket, "secure_value", kind="aadhaar", value=replacement)
        assert "New conversation" in socket.receive_json()["message"]

        socket.send_json({"type": "reset"})
        accepted = send_turn(socket, "secure_value", kind="aadhaar", value=replacement)
        assert any(event["type"] == "field" and event["display"].endswith(replacement[-4:]) for event in accepted)


def test_save_field_refuses_non_fields_and_secure_fields():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        runner = ToolRunner(Session(), send)
        rejected = {
            "address": "12 MG Road", "aadhaar": "234567890124", "pan": "ABCDP1234F",
            "bank_account": "90000000000",
        }
        for name, value in rejected.items():
            assert (await runner.run("save_field", {"name": name, "value": value})).startswith("refused:")
        assert not events

    asyncio.run(go())


def test_nic_eligibility_and_trade_hint():
    async def go():
        runner = ToolRunner(Session(), lambda _event: asyncio.sleep(0))
        await runner.run("find_nic", {"query": "wedding catering"})
        excluded = json.loads(await find_nic("01111"))[0]
        assert excluded["note"] == "excluded: not covered by Udyam"
        assert "note" not in json.loads(await find_nic("01462"))[0]
        trade = json.loads(await find_nic("47110"))[0]
        assert trade["code"] == "47110"
        assert trade["activity_hint"] == "Services"
        assert trade["note"] == "trade: Udyam benefits limited to priority sector lending"
        assert "confirmed and filled" in await runner.run("save_field", {"name": "nic_code", "value": "56210 Event catering"})
        for code in ("01111", "99999", "562100", "56210 Manufacture of bread"):
            assert (await runner.run("save_field", {"name": "nic_code", "value": code})).startswith("refused:")

    asyncio.run(go())


def test_nic_code_without_a_lookup_or_with_a_wrong_suggestion_is_refused():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        session = Session()
        runner = ToolRunner(session, send)
        # An eligible code offered from memory, with no find_nic in this session: refused, nothing stored or sent.
        reply = await runner.run("save_field", {"name": "nic_code", "value": "56210 Event catering"})
        assert reply.startswith("refused:") and "find_nic" in reply
        assert "nic_code" not in session.facts and not events
        # A lookup that returned a different code does not make this one saveable.
        await runner.run("find_nic", {"query": "47110"})
        assert session.nic_suggested == {"47110"}
        reply = await runner.run("save_field", {"name": "nic_code", "value": "56210 Event catering"})
        assert reply.startswith("refused:")
        assert "nic_code" not in session.facts and not events
        # Another session does not inherit the suggestion (no global state), even after this one looked it up.
        other = Session()
        await ToolRunner(other, send).run("find_nic", {"query": "wedding catering"})
        reply = await ToolRunner(session, send).run("save_field", {"name": "nic_code", "value": "56210 Event catering"})
        assert reply.startswith("refused:") and "nic_code" not in session.facts and not events

    asyncio.run(go())


def test_nic_code_from_a_lookup_saves_across_turns_but_eligibility_still_applies():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        session = Session()
        first_turn = ToolRunner(session, send)
        matches = json.loads(await first_turn.run("find_nic", {"query": "wedding catering"}))
        assert matches[0]["code"] == "56210"
        # Eligibility is separate from the suggestion: an excluded code find_nic returned is still refused,
        # and a suggested code with the wrong official title is refused.
        await first_turn.run("find_nic", {"query": "01111"})
        assert "01111" in session.nic_suggested
        excluded_title = nic_titles()["01111"]
        assert (await first_turn.run("save_field", {"name": "nic_code", "value": f"01111 {excluded_title}"})).startswith("refused:")
        assert (await first_turn.run("save_field", {"name": "nic_code", "value": "56210 Manufacture of bread"})).startswith("refused:")
        assert "nic_code" not in session.facts and not events
        # A later turn (a fresh runner on the same session) may save the suggested code: confirmed, filled, no card.
        next_turn = ToolRunner(session, send)
        reply = await next_turn.run("save_field", {"name": "nic_code", "value": "56210 Event catering"})
        assert "confirmed" in reply and not reply.startswith("refused:")
        assert session.facts["nic_code"] == Fact("56210 Event catering", "confirmed")
        assert [event["type"] for event in events] == ["field", "portal_fill"]
        assert events[0] == {"type": "field", "name": "nic_code", "status": "confirmed", "display": "56210 Event catering"}
        assert events[1]["name"] == "nic_code" and events[1]["value"] == "56210 Event catering"

    asyncio.run(go())


def test_demo_starts_without_previous_nic_suggestions_and_looks_up_its_own_example():
    from app.demo import run_demo

    session = Session(nic_suggested={"47110"})

    async def instant(_seconds):
        pass

    async def send(event):
        if event.get("type") == "demo_state" and event["state"] == "running":
            assert not session.nic_suggested
            model_turn = ToolRunner(session, send, allow_portal=False)
            reply = await model_turn.run("save_field", {"name": "nic_code", "value": "47110"})
            assert reply.startswith("refused:") and "find_nic" in reply
        if event.get("action") == "validate_pan":
            asyncio.get_running_loop().call_soon(session.demo_ctl.pan_result, True)

    asyncio.run(run_demo(session, send, sleep=instant))
    assert session.nic_suggested == {"56210"}
    assert session.facts["nic_code"] == Fact("56210 Event catering", "confirmed")


@pytest.mark.parametrize(("investment", "turnover", "label"), [
    (25_000_000, 100_000_000, "Micro"),
    (25_000_000, 100_000_001, "Small"),
    (250_000_000, 1_000_000_000, "Small"),
    (250_000_001, 1, "Medium"),
    (1_250_000_000, 5_000_000_000, "Medium"),
    (1_250_000_000, 5_000_000_001, "Above the Medium limits."),
])
def test_classification_at_thresholds(investment, turnover, label):
    assert asyncio.run(classify(investment, turnover)) == label


# ------------------------------------------------------------------------------------------------------------
# Everyday NIC search: English, Hinglish, and Hindi rank the curated code first.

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


def test_every_keyword_ranks_its_own_code_first():
    entries = json.loads(CATALOG.read_text(encoding="utf-8"))

    async def run():
        for entry in entries:
            for keyword in entry["keywords"]:
                hits = json.loads(await find_nic(keyword))
                assert hits and hits[0]["code"] == entry["code"], keyword

    asyncio.run(run())


# ------------------------------------------------------------------------------------------------------------
# Phase E: the practice portal follows the real form (radios, step reveal, lists from our data, plant, GSTIN,
# defaults, confirms), and it still never looks like the government website.

PORTAL = Path(__file__).resolve().parents[1] / "web" / "portal"
MARKUP = "\n".join((PORTAL / name).read_text(encoding="utf-8") for name in ("index.html", "forms.js"))


def script(name):
    return (PORTAL / name).read_text(encoding="utf-8")


def test_portal_lists_hold_districts_and_all_three_nic_levels(ws_client):
    with ws_client() as client:
        data = client.get("/api/portal/data").json()
    assert "Thane" in data["districts"]["Maharashtra"]
    assert book().place("421301")["district"] in data["districts"][book().place("421301")["state"]]
    nic = data["nic"]
    assert nic["divisions"]["56"] == "Food and beverage service activities"
    assert nic["classes"]["5621"] == "Event catering"
    assert nic["codes"]["56210"] == "Event catering"
    assert all(code[:2] in nic["divisions"] and code[:4] in nic["classes"] for code in nic["codes"])
    assert not any(nic_rule(code) == "excluded" for code in nic["codes"])


def test_every_form_field_has_a_place_on_the_portal():
    portal_fields = set(re.findall(r"^  (\w+): \{ id:", script("forms.js"), re.M))
    assert portal_fields == set(FIELDS)
    for name in portal_fields:
        assert f'"f-{name}"' in MARKUP or f'id="f-{name}"' in MARKUP or f'"{name}"' in MARKUP, name


@pytest.mark.parametrize("name", ["itr_filed", "gstin", "social_category", "gender", "divyang", "activity"])
def test_short_choices_are_radios_with_the_same_values(name):
    assert re.search(rf'^  {name}: \{{ id: "f-{name}", kind: "radio" \}}', script("forms.js"), re.M)
    assert f'<select id="f-{name}"' not in MARKUP
    for value in CHOICES[name]:
        assert value in MARKUP


def test_labels_and_placeholders_follow_the_real_form():
    for text in (
        "1. Aadhaar Number", "Your Aadhaar No", "2. Name of Entrepreneur", "Name as per Aadhaar", "4.1 PAN",
        "ENTER PAN NUMBER", "4.2 Have you filed the ITR for Previous Year(PY) (2024-25)", "4.3 Do you have GSTIN ?",
        "Ref. OM dated 06/08/2020", "as on 31st March of the Previous Year 2024-25", "Example:- 200000.00",
        "EXAMPLE:- SBIN0001624", "Choose State/UT", "Choose District", "Choose DIC", "Search NIC Code",
        "Choose 2 Digit NIC Code", "Add Activity", "Plant/Unit Name", "Add Unit", "Choose Unit Name", "Add Plant",
        "Submit &amp; Get Final OTP",
    ):
        assert text in MARKUP, text
    assert 'id="f-nic_code" type="text"' not in MARKUP  # No free-text NIC box any more.
    assert not re.search(r"[ऀ-ॿ]", MARKUP.replace("Type of Organisation / संगठन के प्रकार", ""))


def test_it_never_passes_as_the_government_website():
    assert "PRACTICE FORM" in MARKUP and "Not the government website" in MARKUP
    assert "NOT A REAL CERTIFICATE" in MARKUP
    for chrome in ("Ministry of Micro", "tricolor", "emblem", "logo", "msme.gov.in"):
        assert chrome.lower() not in MARKUP.lower().replace("ministry of msme vide", "")
    assert "agent" not in MARKUP.lower() and "on your behalf" not in MARKUP.lower()


def test_real_form_defaults_and_step_reveal():
    derived = script("fields.js")
    for line in ('$("consent").checked = true;', 'checkRadio("p_commenced", "Yes");', 'checkRadio("p_nsic", "Yes");',
                 '$("decl-child").checked = true;', '$("decl").checked = true;'):
        assert line in derived
    assert '<section class="step" id="sec-pan" hidden>' in MARKUP and '<div id="sec-rest" hidden>' in MARKUP
    otp = script("submit.js")
    assert otp.index("otpVerified = true;") < otp.index("showStage(Math.max(stage, 1));")
    assert otp.index("panVerified = true;") < otp.index("showStage(2);")


def test_only_trusted_clicks_reach_final_submit():
    demo, fill = script("submit.js"), script("fields.js")
    confirm = fill[fill.index("/* The two confirms"):]
    assert re.search(r'"btn-submit"\)\.addEventListener\("click", function \(event\) \{\s+if \(!event\.isTrusted\) return;', demo)
    assert re.search(r'"btn-final-submit"\)\.addEventListener\("click", function \(event\) \{\s+if \(!event\.isTrusted\) return;', demo)
    assert "if (event.isTrusted) answerConfirm(true);" in confirm and len(re.findall(r"^  \"", confirm, re.M)) == 2
    assert 'btn.id === "btn-submit" || btn.id === "btn-final-submit"' in fill
    assert "submitFinalOtp" not in demo.split("window.addEventListener(\"message\"")[1]


@pytest.mark.parametrize(("heard", "name", "value"), [
    ("I don't think we need GST registration", "gstin", "Exempted"),
    ("We don't manufacture anything, we cook and deliver tiffins so it's services", "activity", "Services"),
    ("House 12, Sector 45, Gurgaon, Haryana", "district", "Gurgaon"),
    ("House 12, Sector 45, Gurgaon, Haryana", "state", "Haryana"),
])
def test_an_owner_named_choice_fills_with_no_card(ws_client, heard, name, value):
    agent, _ = make_agent(calls(function_call("save_field", name=name, value=value)), say("Got it."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text=heard)
    assert name in NO_CARD
    assert {"type": "portal_fill", "name": name, "value": value} in events
    assert not [event for event in events if event["type"] == "readback"]


def test_worker_counts_group_under_business_not_money():
    assert sections(["workers_male"]) == ["business"]
    assert sections(["workers_male", "workers_female", "workers_other"]) == ["business"]
    assert sections(["investment", "turnover"]) == ["money"]


def test_add_plant_waits_for_the_official_address_on_the_portal():
    session, sent = Session(), []

    async def send(event):
        sent.append(event)

    runner = ToolRunner(session, send)
    with pytest.raises(Refused, match="before adding the plant"):
        asyncio.run(runner.portal_action("add_plant"))
    session.filled.update(PLANT_NEEDS)
    assert "first plant/unit" in asyncio.run(runner.portal_action("add_plant"))
    assert sent == [{"type": "portal_action", "action": "add_plant"}]


def test_pan_validation_before_the_aadhaar_otp_tells_the_model_why(ws_client):
    agent, responses = make_agent(say("पहले पोर्टल पर OTP डालिए।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "portal_event", event="pan_validated", ok=False, code="no_otp")
    assert "OTP is not verified yet" in responses.calls[0]["input"][-1]["content"]
    assert '"no_otp"' in (PORTAL.parent / "portal.js").read_text(encoding="utf-8")


def test_cards_are_only_for_names_address_and_numbers():
    risky = {"name", "pan_name", "pan_dob", "business_name", "mobile", "email", "pin", "ifsc",
             "incorporation_date", "start_date", "investment", "turnover", "workers_male", "workers_female",
             "workers_other", *(name for name in FIELDS if name.startswith("address_"))}
    assert NO_CARD == {*CHOICES, "state", "district", "bank_name", "nic_code"}
    assert NO_CARD.isdisjoint(risky) and NO_CARD | risky | set(VAULT_KINDS) == set(FIELDS)


@pytest.mark.parametrize(("aadhaar", "status", "pan_name", "card"), [
    ("Sunita Devi", "confirmed", "SUNITA DEVI", False),
    ("Sunita Devi", "confirmed", "sunita  devi.", False),
    ("Sunita Devi", "confirmed", "SUNITA K DEVI", True),
    ("Sunita Devi", "pending", "SUNITA DEVI", True),
    (None, None, "SUNITA DEVI", True),
])
def test_pan_name_needs_a_card_only_when_it_differs_from_the_confirmed_aadhaar_name(aadhaar, status, pan_name, card):
    async def go():
        events = []

        async def send(event):
            events.append(event)

        session = Session()
        if aadhaar:
            session.facts["name"] = Fact(aadhaar, status)
        result = await ToolRunner(session, send).run("save_field", {"name": "pan_name", "value": pan_name})
        filled = [event for event in events if event["type"] == "portal_fill"]
        assert session.facts["pan_name"].status == ("pending" if card else "confirmed")
        assert bool(filled) is not card
        if card and aadhaar:
            assert "differs from the Aadhaar name" in result

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P13. Input clean-up never loses or invents data.


@settings(max_examples=100, deadline=None)
@given(
    digits=st.from_regex(r"[6-9][0-9]{9}", fullmatch=True),
    spaces=st.lists(st.sampled_from(["", " ", "-", "  "]), min_size=10, max_size=10),
    prefix=st.sampled_from(["", "+91", "+91 ", "+91-"]),
    ifsc=st.from_regex(r"[A-Z]{4}0[A-Z0-9]{6}", fullmatch=True),
    lower_ifsc=st.booleans(),
)
def test_pasted_digits_and_codes_keep_every_character(digits, spaces, prefix, ifsc, lower_ifsc):
    mobile_raw = prefix + "".join(s + d for s, d in zip(spaces, digits))
    mobile_box = InputBox("b1", "mobile", "mobile", "Mobile?", (), "en")
    assert clean_value(mobile_box, mobile_raw) == digits
    assert official_portal.typed("mobile", mobile_raw).endswith(digits)

    ifsc_raw = " ".join([ifsc[:4], ifsc[4:]]) if lower_ifsc else ifsc
    if lower_ifsc:
        ifsc_raw = ifsc_raw.lower()
    ifsc_box = InputBox("b2", "ifsc", "ifsc", "IFSC?", (), "en")
    assert clean_value(ifsc_box, ifsc_raw) == ifsc
    assert official_portal.typed("ifsc", ifsc_raw) == ifsc


@settings(max_examples=80, deadline=None)
@given(
    words=st.lists(st.from_regex(r"[A-Za-z]{2,8}", fullmatch=True), min_size=1, max_size=4),
    dots=st.lists(st.booleans(), min_size=4, max_size=4),
    swap_case=st.booleans(),
    confirmed=st.booleans(),
    extra_word=st.sampled_from(["", " Devi", " Ji"]),
)
def test_pan_aadhaar_same_name_ignores_case_spaces_and_dots_only(words, dots, swap_case, confirmed, extra_word):
    base = " ".join(words)
    styled = "  ".join(f"{w}." if d else w for w, d in zip(words, dots))
    if swap_case:
        styled = styled.swapcase()
    fact = Fact(base, "confirmed" if confirmed else "pending")
    assert same_name(styled, fact) is confirmed
    if extra_word:
        assert same_name(styled + extra_word, fact) is False
    assert same_name(styled, None) is False


@settings(max_examples=80, deadline=None)
@given(
    pin=st.sampled_from(("421301", "122009", "400001", "110001", "560001")),
    state_mode=st.sampled_from(["none", "pending_same", "pending_other", "confirmed_same", "confirmed_other"]),
    district_mode=st.sampled_from(["none", "pending_same", "pending_other", "confirmed_same", "confirmed_other"]),
)
def test_pin_never_overwrites_confirmed_conflicting_state_or_district(pin, state_mode, district_mode):
    place = book().place(pin)
    assert place is not None
    other = {"state": "Rajasthan" if place["state"] != "Rajasthan" else "Gujarat",
             "district": "Jaipur" if place["district"] != "Jaipur" else "Surat"}

    async def go():
        session, events = Session(), []

        async def send(event):
            events.append(event)

        modes = {"state": state_mode, "district": district_mode}
        for loc, mode in modes.items():
            if mode == "pending_same":
                session.facts[loc] = Fact(place[loc], "pending")
            elif mode == "pending_other":
                session.facts[loc] = Fact(other[loc], "pending")
            elif mode == "confirmed_same":
                session.facts[loc] = Fact(place[loc], "confirmed")
            elif mode == "confirmed_other":
                session.facts[loc] = Fact(other[loc], "confirmed")

        notes = await fill_pin_place(session, send, pin)
        has_clash = state_mode == "confirmed_other" or district_mode == "confirmed_other"
        if has_clash:
            assert not [e for e in events if e.get("type") == "portal_fill"]
            assert notes
            for loc, mode in modes.items():
                if mode == "confirmed_other":
                    assert session.facts[loc] == Fact(other[loc], "confirmed")
        else:
            fills = {e["name"]: e["value"] for e in events if e.get("type") == "portal_fill"}
            for loc, mode in modes.items():
                assert session.facts[loc] == Fact(place[loc], "confirmed")
                if mode in ("none", "pending_same", "pending_other"):
                    assert fills.get(loc) == place[loc]
                else:
                    assert loc not in fills

    asyncio.run(go())
