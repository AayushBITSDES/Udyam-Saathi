"""The form: field rules, the NIC activity search, and the practice portal's fidelity to the real form."""

import asyncio
import json
import re
from pathlib import Path

import pytest

from app.agent import plain_yes
from app.fields import CHOICES, FIELDS, Refused, clean_field, owner_named
from app.lookup import book, find_nic, nic_rule, nic_titles, words
from app.session import VAULT_KINDS, Fact, Session
from app.tools import NO_CARD, PLANT_NEEDS, ToolRunner, classify
from tests.conftest import calls, function_call, make_agent, say, send_turn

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


def test_a_verified_otp_and_an_entered_number_are_never_asked_for_again():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        session = Session(otp_verified=True)
        session.store_vault("aadhaar", "234567890124")
        runner = ToolRunner(session, send, heard="Yeah, that's correct.")
        assert "already verified" in await runner.run("portal_action", {"action": "generate_otp"})
        assert (await runner.run("ask_secure", {"kind": "aadhaar", "prompt": "Aadhaar?"})).startswith("refused:")
        assert not events  # No OTP request and no secure box reached the screen.
        after_entry = ToolRunner(session, send, heard="[Owner typed AADHAAR in the secure box ✓]")
        assert (await after_entry.run("ask_secure", {"kind": "aadhaar", "prompt": "Aadhaar?"})).startswith("refused:")
        changing = ToolRunner(session, send, heard="I typed the wrong Aadhaar number")
        assert not (await changing.run("ask_secure", {"kind": "aadhaar", "prompt": "Aadhaar?"})).startswith("refused:")
        assert [event["type"] for event in events] == ["secure_box"]

    asyncio.run(go())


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


def test_a_choice_the_owner_did_not_name_stays_pending(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="organisation_type", value="Proprietary"),
              function_call("save_field", name="divyang", value="No")),
        say("It is free."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="How much does registration cost?")
    assert not [event for event in events if event["type"] == "portal_fill"]
    assert {"type": "field", "name": "organisation_type", "status": "pending", "display": "Proprietary"} in events
    results = [item["output"] for item in responses.calls[1]["input"] if item.get("type") == "function_call_output"]
    assert all("Not a clear spoken choice" in result and "Ask once" in result for result in results)


@pytest.mark.parametrize(("heard", "value", "named"), [
    ("We're a partnership, not proprietary", "Proprietary", False),
    ("Not proprietary", "Proprietary", False),
    ("mahila nahi, purush", "Female", False),
    ("main mahila hoon", "Female", True),
    ("Proprietary, I run it alone", "Proprietary", True),
    ("Proprietary", "Proprietary", True),
    ("It's proprietary", "Proprietary", True),
    ("Should I select Proprietary?", "Proprietary", False),
    ("Is it proprietary", "Proprietary", False),
    ("kya proprietary hai", "Proprietary", False),
    ("It is proprietary", "Proprietary", True),
    ("मैं महिला हूँ।", "Female", True),
    ("I am not in any way proprietary", "Proprietary", False),
    ("मैं महिला हूँ", "Female", True),
    ("महिला नहीं", "Female", False),
    ("GST se chhoot hai", "Exempted", True),
    ("Limited Liability Partnership", "Limited Liability Partnership", True),
    ("Male or female, I'm not sure", "Male", False),
    ("GST ki zaroorat nahi", "Exempted", True),
    ("uh Yeah, uh I think let's go for proprietorship.", "Proprietary", True),
    ("Oh, I guess it's a service.", "Services", True),
    ("uh No, I did not file an income tax return.", "No", True),
    ("Yes, I filed it last year", "Yes", True),
    ("General", "General", True),
    ("I'm general category", "General", True),
    ("I'm a woman", "Female", True),
    ("proprietary or partnership", "Proprietary", False),
    ("Because I work alone", "Proprietary", False),
    ("Should I select Proprietary", "Proprietary", False),
    ("Yes, I did not file it", "Yes", False),
    ("Yes, I did not file it", "No", False),
    ("I am not sure", "No", False),
    ("I didn't file", "No", True),
    ("I have not filed it", "No", True),
    ("I haven't filed", "No", True),
    ("I have not filed it", "Yes", False),
    ("Haan, maine file kiya", "Yes", True),
    ("I filed it", "Yes", True),
    ("No, GST se chhoot hai", "No", False),
    ("Yes, it is services.", "Services", True),
    ("Yeah, we deliver food, different services. So it's technically a service.", "Services", True),
    ("No, it's services", "Services", True),
    ("Not services, we make pickles", "Services", False),
    ("It isnt services, we make pickles", "Services", False),
    ("I dont have GST", "No", True),
    ("maybe proprietary", "Proprietary", False),
    ("Nahi, GST ki zaroorat nahi", "No", False),
    ("No, I don't have GST", "No", True),
])
def test_a_choice_counts_only_when_the_owner_plainly_picks_it(heard, value, named):
    assert owner_named(heard, value) is named


@pytest.mark.parametrize(("text", "confirmed"), [
    ("Yeah, it's correct.", True),
    ("Yeah, they look correct.", True),
    ("Yeah, that's correct. I had told you earlier also.", True),
    ("uh yeah looks good", True),
    ("yes that's right", True),
    ("haan sahi hai", True),
    ("हाँ सब सही है", True),
    ("yes, no changes", True),
    ("haan, koi badlav nahi", True),
    ("हाँ, कोई बदलाव नहीं", True),
    ("होय", True),
    ("Yes, Sunita Mehta", False),
    ("yes but change the name", False),
    ("yes, the turnover is 5 lakh", False),
    ("no", False),
    ("not correct", False),
    ("galat hai", False),
    ("yes, actually it's Aayush Khare", False),
    ("yes 50000", False),
])
def test_a_read_back_yes_allows_a_natural_confirmation(text, confirmed):
    assert plain_yes(text) is confirmed


def test_a_negated_choice_never_reaches_the_portal(ws_client):
    agent, _ = make_agent(calls(function_call("save_field", name="organisation_type", value="Proprietary")), say("OK."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="We're a partnership, not proprietary")
    assert not [event for event in events if event["type"] == "portal_fill"]
    assert {"type": "field", "name": "organisation_type", "status": "pending", "display": "Proprietary"} in events


def test_gstin_is_a_tap_choice_saved_without_a_card(ws_client):
    agent, _ = make_agent(calls(function_call("save_field", name="gstin", value="Exempted")), say("ठीक है।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="GST se chhoot hai")
    assert "gstin" in NO_CARD and CHOICES["gstin"] == ("Yes", "No", "Exempted")
    assert {"type": "portal_fill", "name": "gstin", "value": "Exempted"} in events
    assert not [event for event in events if event["type"] == "readback"]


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


@pytest.mark.parametrize(("field", "bad"), [
    ("address_flat", "Home"),
    ("address_flat", "my home"),
    ("address_flat", "Ghar"),
    ("address_road", "Home"),
    ("address_road", "N/A"),
    ("address_road", "-"),
    ("address_premises", "Office"),
])
def test_address_line_rejects_generic_placeholders(field, bad):
    with pytest.raises(Refused):
        clean_field(field, bad)


@pytest.mark.parametrize(("field", "good"), [
    ("address_flat", "12"),
    ("address_flat", "House 12, Sector 45"),
    ("address_road", "MG Road"),
    ("address_premises", "Home Bakery Building"),
])
def test_address_line_accepts_real_values(field, good):
    assert clean_field(field, good) == good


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
