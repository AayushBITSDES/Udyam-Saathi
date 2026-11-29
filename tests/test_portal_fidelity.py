"""Phase E: the practice portal follows the real form (radios, step reveal, lists from our data, plant,
GSTIN, defaults, confirms), and it still never looks like the government website."""

import asyncio
import re
from pathlib import Path

import pytest

from app.fields import CHOICES, FIELDS, Refused
from app.nic import nic_rule
from app.pin import book
from app.session import Session
from app.tools import NO_CARD, PLANT_NEEDS, ToolRunner
from tests.conftest import calls, function_call, make_agent, say, send_turn

PORTAL = Path(__file__).resolve().parents[1] / "web" / "portal"
MARKUP = "\n".join((PORTAL / name).read_text(encoding="utf-8") for name in ("index.html", "form-details.js", "form-other.js"))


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
    portal_fields = set(re.findall(r"^  (\w+): \{ id:", script("data.js"), re.M))
    assert portal_fields == set(FIELDS)
    for name in portal_fields:
        assert f'"f-{name}"' in MARKUP or f'id="f-{name}"' in MARKUP or f'"{name}"' in MARKUP, name


@pytest.mark.parametrize("name", ["itr_filed", "gstin", "social_category", "gender", "divyang", "activity"])
def test_short_choices_are_radios_with_the_same_values(name):
    assert re.search(rf'^  {name}: \{{ id: "f-{name}", kind: "radio" \}}', script("data.js"), re.M)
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
    derived = script("derived.js")
    for line in ('$("consent").checked = true;', 'checkRadio("p_commenced", "Yes");', 'checkRadio("p_nsic", "Yes");',
                 '$("decl-child").checked = true;', '$("decl").checked = true;'):
        assert line in derived
    assert '<section class="step" id="sec-pan" hidden>' in MARKUP and '<div id="sec-rest" hidden>' in MARKUP
    otp = script("otp.js")
    assert otp.index("otpVerified = true;") < otp.index("showStage(Math.max(stage, 1));")
    assert otp.index("panVerified = true;") < otp.index("showStage(2);")


def test_only_trusted_clicks_reach_final_submit():
    demo, confirm, fill = script("demo.js"), script("confirm.js"), script("fill.js")
    assert re.search(r'"btn-submit"\)\.addEventListener\("click", function \(event\) \{\s+if \(!event\.isTrusted\) return;', demo)
    assert re.search(r'"btn-final-submit"\)\.addEventListener\("click", function \(event\) \{\s+if \(!event\.isTrusted\) return;', demo)
    assert "if (event.isTrusted) answerConfirm(true);" in confirm and len(re.findall(r"^  \"", confirm, re.M)) == 2
    assert 'btn.id === "btn-submit" || btn.id === "btn-final-submit"' in fill
    assert "submitFinalOtp" not in demo.split("window.addEventListener(\"message\"")[1]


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
    assert '"no_otp"' in (PORTAL.parent / "portal-bridge.js").read_text(encoding="utf-8")
