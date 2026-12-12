"""The form: field rules, NIC codes and find_nic, and the practice portal's fidelity to the real form."""

import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from hypothesis import given, settings, strategies as st

from app import official_portal
from app.agent import Agent
from app.fields import CHOICES, FIELDS, InputBox, Refused, clean_value, fill_pin_place
from app.lookup import book
from app.nic import NicError, NicSearch, find_nic, nic_documents, nic_names, nic_rule, nic_titles
from app.session import VAULT_KINDS, Fact, Session
from app.tools import NO_CARD, PLANT_NEEDS, ToolRunner, classify, same_name, sections
from tests.conftest import FakeResponses, ScriptedSpeech, calls, function_call, make_agent, say, send_turn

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
        return SimpleNamespace(data=[SimpleNamespace(embedding=vector(text)) for text in request["input"]])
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
        title = nic_titles()["95120"]
        for value in ("95120 | 47414", f"95120 {title} | 47414 | 56210 Event catering"):
            assert "confirmed and filled" in await runner.run("save_field", {"name": "nic_code", "value": value})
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
