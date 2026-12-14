"""Regressions from the simulated owner conversations, with a scripted model and no network."""

import asyncio
import base64

import pytest

from app.fields import FIELDS, OPTIONAL_FIELDS, Refused, build_box, clean_field, clean_value, readiness_note
from app.session import PAN_DETAILS, Fact, Session, normalize_secret
from app.tools import ToolRunner
from tests.conftest import ScriptedSpeech, ack_fill, calls, function_call, has_fill, make_agent, say, send_turn


def checklist(request):
    state = next(item["content"] for item in request["input"] if item.get("role") == "developer")
    return next(line for line in state.splitlines() if line.startswith("Still needed before Submit"))


def done_or_sent(request, name):
    """Off the checklist, or sent and only waiting for the portal's acknowledgement (which races the model)."""
    state = next(item["content"] for item in request["input"] if item.get("role") == "developer")
    sent = next((line for line in state.splitlines() if "Sent to the form but not yet confirmed taken" in line), "")
    return name not in checklist(request) or name in sent.split("taken:", 1)[-1].split(".")[0]


def test_typed_account_fills_before_the_model_replies_and_never_enters_its_input(ws_client):
    account = "12345678901"
    agent, responses = make_agent(say("Next, what do you make?"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "secure_value", kind="bank_account", value=account, ack_fills=True)
    fills = [e for e in events if e["type"] == "portal_fill"]
    assert len(fills) == 1 and has_fill(fills, "bank_account", account)
    assert account not in str(responses.calls)
    assert done_or_sent(responses.calls[0], "bank_account")


def test_account_from_photo_still_waits_for_the_owner(ws_client):
    account = "12345678901"
    agent, responses = make_agent(
        calls(function_call("fill_portal", names=["bank_account"]),
              function_call("read_back", names=["bank_account"])),
        say("Check the account."), say("Thanks."),
    )
    speech = ScriptedSpeech(fields={"bank_account": account})
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "document", kind="passbook", mime="image/png", b64=base64.b64encode(b"test").decode())
        assert not any(e["type"] == "portal_fill" for e in events)
        assert "bank_account" in checklist(responses.calls[-1])
        card = next(e["id"] for e in events if e["type"] == "readback")
        confirmed = send_turn(socket, "readback_yes", card=card, ack_fills=True)
    assert has_fill(confirmed, "bank_account", account)
    assert done_or_sent(responses.calls[-1], "bank_account")
    assert account not in str(responses.calls)


def test_checklist_refreshes_between_tool_rounds(ws_client):
    agent, responses = make_agent(calls(function_call("save_field", name="gender", value="Female")), say("Thanks."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text="Female", ack_fills=True)
    assert "gender" in checklist(responses.calls[0])
    assert done_or_sent(responses.calls[1], "gender")


def test_pan_replay_correction_late_success_and_reopen():
    async def run():
        events = []

        async def send(event):
            events.append(event)
            ack_fill(session, event)  # A stand-in portal that takes every fill.

        session = Session(otp_verified=True)
        session.store_vault("pan", "ABCDE1234F")
        session.facts = {"organisation_type": Fact("Proprietary", "confirmed"),
                         "pan_name": Fact("Sunita Devi", "confirmed"), "pan_dob": Fact("01/01/1980", "confirmed")}
        runner = ToolRunner(session, send, heard="I run a partnership")
        await runner.fill_portal(list(PAN_DETAILS))
        await runner.portal_action("validate_pan")
        session.validate_pan(True)
        events.clear()
        session.store_vault("pan", "ABCDE1234F")
        await runner.fill_portal(list(PAN_DETAILS))
        assert not events and session.pan_validated
        assert "PAN validation" not in readiness_note(session)

        await runner.save_field("organisation_type", "Partnership")
        assert not session.pan_validated and "PAN validation" in readiness_note(session)
        await runner.portal_action("validate_pan")
        session.store_vault("pan", "ABCDE1235F")
        await runner.fill_portal(["pan"])
        session.validate_pan(True)  # Answer to the request for the old PAN.
        assert not session.pan_validated
        await runner.portal_action("validate_pan")
        session.validate_pan(True)
        assert session.pan_validated
        session.validate_pan(False)
        assert not session.pan_validated
        session.validate_pan(True)
        session.clear_portal_approvals(reopened=True)
        session.filled.clear()
        events.clear()
        await runner.fill_portal(list(PAN_DETAILS))
        assert [e["name"] for e in events] == list(PAN_DETAILS)
        assert "PAN validation" in readiness_note(session)

    asyncio.run(run())


def test_checklist_counts_required_fields_approvals_and_plant_only():
    session = Session(filled=set(FIELDS) - OPTIONAL_FIELDS - {"bank_name"})
    note = readiness_note(session)
    for gap in ("bank_name", "Aadhaar OTP", "PAN validation", "add_plant"):
        assert gap in note
    session.otp_verified = True
    session.validate_pan(True)
    session.filled.add("bank_name")

    async def send(event):
        assert event["action"] == "add_plant"

    asyncio.run(ToolRunner(session, send).portal_action("add_plant"))
    assert readiness_note(session).endswith(": none.")
    session.clear_portal_approvals(reopened=True)
    assert "add_plant" in readiness_note(session)
    assert not readiness_note(Session(official=True))
    assert not readiness_note(Session(demo=True))


@pytest.mark.parametrize(("name", "typed", "expected"), [
    ("mobile", "+૯૧ ૯૮૨૫૦૧૨૩૪૫", "9825012345"), ("pin", "४२१३०१", "421301"),
    ("ifsc", "SBIN০০০১৬২৪", "SBIN0001624"),
])
def test_digit_boxes_normalize_before_validation(name, typed, expected):
    box = build_box(Session(), name, "Enter it", [])
    assert clean_value(box, typed) == expected
    assert clean_field(name, typed) == expected


@pytest.mark.parametrize("said", [
    "9876543210", "+91 98765 43210", "+919876543210", "(+91) 98765-43210", "91 98765 43210", "0 98765 43210",
    "09876543210",
])
def test_a_mobile_said_in_chat_reaches_the_form_as_its_ten_digits(said):
    """The official form turns "+91 98765 43210" into 919876543210, so chat and the box keep the same 10 digits."""
    assert clean_field("mobile", said) == "9876543210"
    assert clean_value(build_box(Session(), "mobile", "Mobile?", []), said) == "9876543210"


@pytest.mark.parametrize("said", ["919876543210", "1234567890", "98765 4321", "+44 98765 43210", "234567890124"])
def test_a_mobile_run_into_a_prefix_or_of_the_wrong_shape_is_refused(said):
    # A 91 or 0 run straight into the digits could be an Aadhaar or bank account typed in the wrong place.
    with pytest.raises(Refused):
        clean_field("mobile", said)


def test_the_demo_number_is_still_taken():
    assert clean_field("mobile", "0000000042") == "0000000042"


def test_decimal_normalization_does_not_change_free_text_or_accept_lookalikes():
    assert clean_field("workers_male", "१२") == "12"
    assert clean_field("investment", "८०,०००") == "80,000"
    assert clean_field("pan_dob", "०१/०२/१९८०") == "01/02/1980"
    assert normalize_secret("pan", "ABCDE१२३४F") == "ABCDE1234F"
    assert clean_field("business_name", "Shop १२") == "Shop १२"
    with pytest.raises(Refused):
        clean_field("pin", "४२१३०²")
