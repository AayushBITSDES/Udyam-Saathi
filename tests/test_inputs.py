"""Owner input: the smart input boxes and tap options, and read-back cards with their confirmation."""

import asyncio
import base64

import pytest
from fastapi import WebSocket

from app import main
from app.agent import instructions
from app.lookup import book, find_pin
from app.session import Fact, Session
from tests.conftest import (
    ScriptedSpeech,
    calls,
    function_call,
    make_agent,
    say,
    send_turn,
)

# ------------------------------------------------------------------------------------------------------------
# Phase C: input boxes and tap options, the card policy, grouped cards, PIN lookup and IFSC.

def kinds(events):
    return [event["type"] for event in events]


def of(events, kind):
    return [event for event in events if event["type"] == kind]


def open_box(socket, name, options=(), prompt="Bataiye"):
    events = send_turn(socket, "user_text", text="aage chalo")
    boxes = of(events, "input_box")
    assert len(boxes) == 1 and boxes[0]["name"] == name
    order = kinds(events)
    assert order.index("assistant") < order.index("input_box")  # The box sits under the spoken question.
    return boxes[0], events


def ask(name, *options, prompt="Bataiye"):
    return calls(function_call("ask_input", name=name, prompt=prompt, options=list(options)))


def last_note(responses):
    return responses.calls[-1]["input"][-1]["content"]


@pytest.mark.parametrize("bad", ["987654321", "98765432101", "5876543210", "98765abcde"])
def test_mobile_box_accepts_only_ten_digits_starting_6_to_9(ws_client, bad):
    agent, responses = make_agent(ask("mobile"), say("Mobile number neeche box mein daaliye."),
                                  say("Mil gaya. Ab email?"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "mobile")
        assert box["kind"] == "mobile" and box["options"] == []
        rejected = send_turn(socket, "input_value", box=box["id"], value=bad)
        assert of(rejected, "input_error") and not of(rejected, "field") and len(responses.calls) == 2
        events = send_turn(socket, "input_value", box=box["id"], value="+91 98765 43210")
    assert {"type": "field", "name": "mobile", "status": "confirmed", "display": "9876543210"} in events
    assert {"type": "portal_fill", "name": "mobile", "value": "9876543210"} in events
    assert not of(events, "readback")
    assert "mobile = 9876543210" in last_note(responses)


def test_tap_on_male_saves_gender_with_no_card(ws_client):
    agent, responses = make_agent(ask("gender"), say("Gender बता दीजिए।"), say("ठीक है। अब mobile number?"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "gender")
        assert box["kind"] == "choice"
        assert [option["value"] for option in box["options"]] == ["Male", "Female", "Others"]
        events = send_turn(socket, "input_value", box=box["id"], value="Male")
    assert {"type": "transcript", "text": "Male", "input": "gender"} in events
    assert {"type": "field", "name": "gender", "status": "confirmed", "display": "Male"} in events
    assert {"type": "portal_fill", "name": "gender", "value": "Male"} in events
    assert not of(events, "readback")
    assert "gender = Male" in last_note(responses)


def test_a_spoken_no_on_a_yes_no_field_is_saved(ws_client):
    # A clear no saves the answer. Saving it again must leave that confirmation intact.
    agent, responses = make_agent(
        calls(function_call("save_field", name="divyang", value="No")),
        say("ठीक है।"),
        calls(function_call("save_field", name="divyang", value="No"),
              function_call("fill_portal", names=["divyang"])),
        say("That's already filled."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        spoken = send_turn(socket, "user_text", text="nahi, divyang nahi hoon")
        asked = send_turn(socket, "user_text", text="Should I say no?")
    assert {"type": "portal_fill", "name": "divyang", "value": "No"} in spoken
    assert not of(spoken, "readback")
    assert not of(asked, "field")
    assert of(asked, "portal_fill") == [{"type": "portal_fill", "name": "divyang", "value": "No"}]
    assert "already confirmed and filled" in results_from(responses)[0]


def test_confirmed_input_box_reopens_only_for_an_owner_correction(ws_client):
    agent, responses = make_agent(
        ask("pin"), say("What's the PIN code?"),
        ask("pin"), say("Got it. What's the rest of the address?"),
        ask("pin"), say("What street is that on?"),
        ask("pin"), say("What's the updated PIN code?"),
        say("Got it."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "pin")
        accepted = send_turn(socket, "input_value", box=box["id"], value="421301")
        unrelated = send_turn(socket, "user_text", text="[Owner typed change my PIN] Station Road")
        correction = send_turn(socket, "user_text", text="I need to change my PIN.")
        changed, = of(correction, "input_box")
        updated = send_turn(socket, "input_value", box=changed["id"], value="421103")
    assert not of(accepted + unrelated, "input_box")
    assert all("already confirmed" in responses.calls[index]["input"][-1]["output"] for index in (3, 5))
    assert changed["name"] == "pin"
    assert {"type": "portal_fill", "name": "pin", "value": "421103"} in updated


def test_the_secure_box_and_readback_are_offered_on_separate_turns(ws_client):
    check_name = function_call("read_back", names=["name"])
    generate = function_call("portal_action", action="generate_otp")
    agent, responses = make_agent(
        calls(function_call("ask_secure", kind="aadhaar", prompt="Enter Aadhaar"),
              function_call("save_field", name="name", value="Sunita Devi"), check_name, generate),
        say("Enter Aadhaar in the secure box."),
        calls(check_name),
        say("Does the name look right?"),
        calls(function_call("confirm_fields", names=["name"]),
              function_call("fill_portal", names=["aadhaar"]), generate),
        say("Enter the OTP."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        opened = send_turn(socket, "user_text", text="My name is Sunita Devi.")
        received = send_turn(socket, "secure_value", kind="aadhaar", value="234567890124")
        card, = of(received, "readback")
        ready = send_turn(socket, "user_text", text="Yes, that's right.", card=card["id"])
    assert of(opened, "secure_box") and not of(opened, "readback")
    assert not of(opened, "portal_action") and not of(opened, "show_tab")
    assert all(item["output"].startswith("refused:") for item in responses.calls[1]["input"][-2:])
    assert of(received, "readback") and not of(received, "secure_box")
    assert [event["name"] for event in of(ready, "portal_fill")] == ["name", "aadhaar"]
    assert of(ready, "portal_action") == [{"type": "portal_action", "action": "generate_otp"}]


def test_spoken_business_name_and_address_make_one_grouped_card(ws_client):
    fields = {"business_name": "Sunita Catering", "address_flat": "12", "address_road": "Station Road",
              "address_city": "Kalyan"}
    agent, _ = make_agent(
        calls(*(function_call("save_field", name=name, value=value) for name, value in fields.items())),
        calls(function_call("read_back", names=list(fields))),
        say("Business ka naam aur pata, ek baar check kar lijiye."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="Sunita Catering, 12 Station Road, Kalyan")
    cards = of(events, "readback")
    assert len(cards) == 1 and [item["name"] for item in cards[0]["items"]] == list(fields)
    assert cards[0]["sections"] == ["business", "address"]


def test_find_pin_offers_shahad_and_kalyan():
    result = find_pin("Shahad", "Kalyan")
    assert "421103 · Shahad" in result and "421301 · Kalyan" in result
    assert result.index("421103") < result.index("421301")
    assert "110092" in find_pin("Laxmi Nagar", "Delhi").split(";")[0]
    assert find_pin("", "").startswith("refused")
    assert book().place("421301")["district"] == "Thane"


def test_chosen_pin_fills_state_and_district(ws_client):
    agent, responses = make_agent(
        calls(function_call("find_pin", locality="Shahad", city="Kalyan", district="", state="")),
        ask("pin", "421103 · Shahad", "421301 · Kalyan"),
        say("Inmein se aapka PIN kaunsa hai?"),
        say("Badhiya."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "pin")
        assert [option["label"] for option in box["options"]] == ["421103 · Shahad", "421301 · Kalyan"]
        events = send_turn(socket, "input_value", box=box["id"], value="421301")
    filled = {event["name"]: event["value"] for event in of(events, "portal_fill")}
    assert filled == {"pin": "421301", "state": "Maharashtra", "district": "Thane"}
    assert {"type": "transcript", "text": "421301 · Kalyan", "input": "pin"} in events
    assert "Shahad" in responses.calls[1]["input"][-1]["output"]  # find_pin's result reached the model.


def test_pin_in_another_state_asks_instead_of_overwriting(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="state", value="Gujarat")),  # Confirmed and filled as said.
        ask("pin"), say("PIN code?"), say("Ek baar check karte hain."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        said = send_turn(socket, "user_text", text="Gujarat")
        assert not of(said, "readback") and {"type": "portal_fill", "name": "state", "value": "Gujarat"} in said
        box = of(said, "input_box")[0]
        events = send_turn(socket, "input_value", box=box["id"], value="421301")
    assert {event["name"] for event in of(events, "portal_fill")} == {"pin"}
    assert "Ask which is right" in last_note(responses)


def test_ifsc_offers_the_passbook_and_typed_ifsc_names_the_bank(ws_client):
    agent, responses = make_agent(ask("ifsc"), say("पासबुक की photo भेज देंगे? या IFSC type कर दीजिए।"),
                                  say("State Bank of India, मिल गया।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "ifsc")
        assert box["kind"] == "ifsc"
        bad = send_turn(socket, "input_value", box=box["id"], value="SBIN1001624")
        assert of(bad, "input_error")
        events = send_turn(socket, "input_value", box=box["id"], value="sbin0001624")
    filled = {event["name"]: event["value"] for event in of(events, "portal_fill")}
    assert filled == {"ifsc": "SBIN0001624", "bank_name": "State Bank of India"}
    assert "passbook" in instructions().lower()


def test_secure_values_never_go_into_boxes_or_options(ws_client):
    aadhaar = "234123412346"
    agent, responses = make_agent(
        say("Mil gaya."),
        ask("pin", f"{aadhaar[:6]} · {aadhaar}"),
        calls(function_call("ask_input", name="mobile", prompt="Is 2341 2341 2346 aapka?", options=[])),
        say("Theek hai."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value=aadhaar)
        events = send_turn(socket, "user_text", text="aage")
    assert not of(events, "input_box")
    outputs = [item["output"] for item in responses.calls[-1]["input"] if item.get("type") == "function_call_output"]
    assert len(outputs) == 2 and all(output.startswith("refused") for output in outputs)
    assert all(aadhaar not in str(call["input"]) for call in responses.calls)


def test_new_reply_closes_the_box_and_a_stale_answer_is_refused(ws_client):
    agent, responses = make_agent(ask("email"), say("Email?"), say("Koi baat nahi, baad mein."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "email")
        events = send_turn(socket, "user_text", text="email nahi hai")
        assert {"type": "input_closed", "id": box["id"]} in events
        assert kinds(events).index("input_closed") < kinds(events).index("assistant")
        late = send_turn(socket, "input_value", box=box["id"], value="a@example.com")
        assert {"type": "input_closed", "id": box["id"]} in late
        assert socket.receive_json()["type"] == "error"
    assert len(responses.calls) == 3


def test_one_prompt_widget_per_turn(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"]),
              function_call("ask_input", name="gender", prompt="Gender?", options=[])),
        say("Naam check kar lijiye."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="Sunita Devi")
    assert len(of(events, "readback")) == 1 and not of(events, "input_box")
    assert responses.calls[1]["input"][-1]["output"].startswith("refused")


def test_a_secure_number_typed_into_an_input_box_is_refused(ws_client):
    bank = "9876543210"
    agent, responses = make_agent(say("Mil gaya."), ask("mobile"), say("Mobile?"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="bank_account", value=bank)
        box, _ = open_box(socket, "mobile")
        events = send_turn(socket, "input_value", box=box["id"], value=bank)
    assert of(events, "input_error") and not of(events, "portal_fill") and not of(events, "transcript")
    assert all(bank not in str(call["input"]) for call in responses.calls)


# ------------------------------------------------------------------------------------------------------------
# Confirmation applies to the exact values shown to the owner.

PAN = "ABCDP1234F"
PHOTO = {"kind": "pan", "b64": base64.b64encode(b"fake photo").decode(), "mime": "image/png"}


def effects(events, event_type):
    return [event for event in events if event["type"] == event_type]


def test_tap_approves_only_the_shown_batch(ws_client):
    optional = {
        "address_road": "Station Road", "address_block": "B",
        "address_premises": "Sai Krupa", "workers_other": "1",
    }
    shown = {"name": "Sunita Devi", "pin": "421301", "pan_dob": "05/03/1995", **optional}
    agent, responses = make_agent(
        say("PAN ready for review."),
        calls(
            *(function_call("save_field", name=name, value=value) for name, value in shown.items()),
            function_call("save_field", name="email", value="sunita@example.com"),
            function_call("read_back", names=[*shown, "pan"]),
        ),
        say("Please check."),
        say("Filled."),
    )
    with ws_client(agent, ScriptedSpeech(fields={"pan": PAN})) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "document", **PHOTO)
        events = send_turn(socket, "user_text", text="These are my details.")
        card, = effects(events, "readback")
        assert card["items"] == [
            *({"name": name, "display": "5 March 1995" if name == "pan_dob" else value}
              for name, value in shown.items()),
            {"name": "pan", "display": "XXXX XXXX 234F"},
        ]
        assert {"type": "field", "name": "email", "status": "pending", "display": "sunita@example.com"} in events
        wrong = send_turn(socket, "readback_yes", card="wrong-id")
        assert not effects(events + wrong, "portal_fill") and not effects(wrong, "readback_confirmed")
        approved = send_turn(socket, "readback_yes", card=card["id"])
        replay = send_turn(socket, "readback_yes", card=card["id"])
    assert {"type": "readback_confirmed", "id": card["id"]} in approved
    assert {event["name"]: event["value"] for event in effects(approved, "portal_fill")} == {
        **shown, "pan": PAN, "state": "Maharashtra", "district": "Thane",
    }
    assert "email" not in {event["name"] for event in effects(approved, "portal_fill")}
    assert "pan_dob: 5 March 1995" in responses.calls[2]["input"][-1]["output"]
    assert not effects(replay, "portal_fill")


def test_confirmed_pin_on_card_fills_state_and_district_and_flags_clash(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="pin", value="122009"),
              function_call("read_back", names=["pin"])),
        say("Check the PIN."),
        calls(function_call("confirm_fields", names=["pin"])),
        say("Got it."),
        calls(function_call("save_field", name="state", value="Gujarat"),
              function_call("save_field", name="pin", value="421301"),
              function_call("read_back", names=["pin"])),
        say("Check the updated PIN."),
        calls(function_call("confirm_fields", names=["pin"])),
        say("Which state is right?"),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        first = send_turn(socket, "user_text", text="PIN is 122009")
        card, = effects(first, "readback")
        confirmed = send_turn(socket, "user_text", text="Yes boss, it's correct", card=card["id"])
        assert {e["name"]: e["value"] for e in effects(confirmed, "portal_fill")} == {
            "pin": "122009", "state": "Haryana", "district": "Gurgaon",
        }
        second = send_turn(socket, "user_text", text="Actually Gujarat, PIN 421301")
        card2, = effects(second, "readback")
        clashed = send_turn(socket, "user_text", text="Yes", card=card2["id"])
    assert {e["name"]: e["value"] for e in effects(clashed, "portal_fill")} == {"pin": "421301"}
    assert "Ask which is right" in results_from(responses)[-1]


def test_confirm_fields_requires_the_whole_card_and_never_confirms_off_card_drafts(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("save_field", name="pin", value="421301"),
              function_call("save_field", name="email", value="sunita@example.com"),
              function_call("read_back", names=["name", "pin"])),
        say("Check name and PIN."),
        calls(function_call("confirm_fields", names=["name"]),
              function_call("confirm_fields", names=["name", "pin", "email"]),
              function_call("confirm_fields", names=["name", "pin"])),
        say("Confirmed."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        card, = effects(send_turn(socket, "user_text", text="Sunita Devi, 421301, sunita@example.com"), "readback")
        approved = send_turn(socket, "user_text", text="Yeah, okay, cool. Then it's fine.", card=card["id"])
    outputs = results_from(responses)
    assert outputs[0].startswith("refused:") and outputs[1].startswith("refused:")
    assert outputs[2].startswith("Confirmed and filled")
    filled = {e["name"]: e["value"] for e in effects(approved, "portal_fill")}
    assert filled == {"name": "Sunita Devi", "pin": "421301", "state": "Maharashtra", "district": "Thane"}
    assert "email" not in filled


@pytest.mark.parametrize("reply", ["typed", "spoken", "late", "tap-after-error", "no", "missing", "null", "wrong"])
def test_free_form_yes_requires_the_card_to_be_last(ws_client, reply):
    approved = reply in ("typed", "spoken", "tap-after-error")
    confirm_all = function_call("confirm_fields", names=["name", "business_name", "investment"])
    second_round = (
        [] if reply == "tap-after-error"
        else [calls(confirm_all)] if reply in ("typed", "spoken")
        else [calls(function_call("fill_portal", names=["name"]))] if reply == "no"
        else [calls(confirm_all, function_call("fill_portal", names=["name"]))]
    )
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("save_field", name="business_name", value="Sunita Catering"),
              function_call("save_field", name="investment", value="20000"),
              function_call("read_back", names=["name", "business_name", "investment"])),
        say("Please check."),
        *second_round,
        say("Understood."),
    )
    # Use keyless audio for the intervening error. Spoken approval uses a fake STT provider.
    speech = ScriptedSpeech("Yes boss, it's correct") if reply == "spoken" else None
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        initial = send_turn(socket, "user_text", text="Sunita Devi, Sunita Catering, investment 20000")
        card, = effects(initial, "readback")
        assert not effects(initial, "portal_fill")
        if reply in ("late", "tap-after-error"):
            socket.send_json({"type": "audio", "id": "intervening"})
            assert socket.receive_json()["type"] == "error"

        if reply == "tap-after-error":
            result = send_turn(socket, "readback_yes", card=card["id"])
        elif reply == "spoken":
            result = send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(),
                               mime="audio/webm", card=card["id"])
        else:
            card_field = {} if reply == "missing" else {"card": {"null": None, "wrong": "stale"}.get(reply, card["id"])}
            result = send_turn(socket, "user_text", text="नहीं" if reply == "no" else "हाँ, सही है।", **card_field)

    if approved:
        assert effects(result, "readback_confirmed") == [{"type": "readback_confirmed", "id": card["id"]}]
        assert effects(result, "portal_fill") == [
            {"type": "portal_fill", "name": "name", "value": "Sunita Devi"},
            {"type": "portal_fill", "name": "business_name", "value": "Sunita Catering"},
            {"type": "portal_fill", "name": "investment", "value": "20000"},
        ]
        assert "filled" in str(responses.calls[-1]["input"][-2:]).lower()
    else:
        assert not effects(result, "readback_confirmed") and not effects(result, "portal_fill")
        assert all(out.startswith("refused:") for out in results_from(responses))
        assert responses.calls[2]["input"][-1]["content"] == ("नहीं" if reply == "no" else "हाँ, सही है।")


def results_from(responses):
    return [item["output"] for item in responses.calls[-1]["input"] if item.get("type") == "function_call_output"]


def test_queued_yes_cannot_approve_a_card_published_by_the_current_turn(ws_client, monkeypatch):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."),
        calls(function_call("confirm_fields", names=["name"]), function_call("fill_portal", names=["name"])),
        say("Please confirm the current card."),
    )
    early_reply_received = asyncio.Event()
    receive_json = WebSocket.receive_json
    create = responses.create

    async def observe_receive(socket):
        message = await receive_json(socket)
        if message.get("id") == "early-yes":
            early_reply_received.set()
        return message

    async def pause_before_reply(**kwargs):
        if len(responses.calls) == 1:
            await asyncio.wait_for(early_reply_received.wait(), timeout=5)
        return await create(**kwargs)

    monkeypatch.setattr(WebSocket, "receive_json", observe_receive)
    monkeypatch.setattr(responses, "create", pause_before_reply)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "Sunita Devi"})
        for event_type in ("thinking", "transcript", "ai_view", "field"):
            assert socket.receive_json()["type"] == event_type
        socket.send_json({"type": "user_text", "text": "Yes", "card": None, "id": "early-yes"})
        while (event := socket.receive_json())["type"] in ("assistant_start", "assistant_delta"):
            pass
        assert event["type"] == "assistant"
        assert socket.receive_json()["type"] == "readback"
        assert socket.receive_json() == {"type": "thinking", "on": False}
        events = []
        while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
            events.append(event)

    assert not effects(events, "readback_confirmed") and not effects(events, "portal_fill")
    request = responses.calls[2]["input"]
    assert request[-1] == {"role": "user", "content": "Yes"}
    assert "name=pending" in request[-2]["content"]
    assert results_from(responses)[-1].startswith("refused:")


def test_correction_reaches_model_and_neither_old_tap_nor_late_yes_fills(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."),
        calls(function_call("save_field", name="name", value="Sunita Mehta"),
              function_call("fill_portal", names=["name"])),
        say("I corrected the draft."),
        calls(function_call("confirm_fields", names=["name"]), function_call("fill_portal", names=["name"])),
        say("Please check the draft."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        initial = send_turn(socket, "user_text", text="Sunita Devi")
        card, = effects(initial, "readback")
        correction = "Yes, Sunita Mehta"
        corrected = send_turn(socket, "user_text", text=correction, card=card["id"])
        stale = send_turn(socket, "readback_yes", card=card["id"])
        late = send_turn(socket, "user_text", text="Yes")
    assert responses.calls[2]["input"][-1]["content"] == correction
    assert {"type": "field", "name": "name", "status": "pending", "display": "Sunita Mehta"} in corrected
    assert {"type": "readback_cancelled", "id": card["id"]} in corrected
    assert not effects(corrected + stale + late, "readback_confirmed")
    assert not effects(initial + corrected + stale + late, "portal_fill")


def test_snapshot_change_blocks_the_entire_card(ws_client, monkeypatch):
    session = Session()
    monkeypatch.setattr(main, "Session", lambda **_: session)
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("save_field", name="pin", value="421301"),
              function_call("read_back", names=["name", "pin"])),
        say("Please check."),
        calls(function_call("fill_portal", names=["pin"])),
        say("The PIN is still a draft."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        card, = effects(send_turn(socket, "user_text", text="Sunita Devi, 421301"), "readback")
        # Simulate a changed draft with the previous card still active.
        session.facts["name"] = Fact("Sunita Mehta", "pending")
        tap = send_turn(socket, "readback_yes", card=card["id"])
        later = send_turn(socket, "user_text", text="Fill the PIN")
    assert {"type": "readback_cancelled", "id": card["id"]} in tap
    assert not effects(tap + later, "readback_confirmed") and not effects(tap + later, "portal_fill")


def test_refused_readback_and_mixed_fill_have_no_partial_effects(ws_client):
    agent, responses = make_agent(
        say("PAN received."),
        calls(function_call("save_field", name="address_city", value="Kalyan"),
              function_call("read_back", names=["address_city", "bank_account"]),
              function_call("confirm_fields", names=["address_city"]),
              function_call("fill_portal", names=["pan", "address_city"])),
        say("Please share your email."),
        calls(function_call("confirm_fields", names=["address_city"]),
              function_call("fill_portal", names=["pan", "address_city"])),
        say("The city still needs checking."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="pan", value=PAN)
        refused = send_turn(socket, "user_text", text="Kalyan")
        assert sum(item.startswith("refused:") for item in results_from(responses)) == 3
        unrelated = send_turn(socket, "user_text", text="Yes, I work alone.")
    assert not effects(refused + unrelated, "readback")
    assert not effects(refused + unrelated, "portal_fill")


def test_failed_turn_cannot_publish_a_readback(ws_client):
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        *[calls(function_call("read_back", names=["name"]))] * 11,
        calls(function_call("fill_portal", names=["name"])),
        say("Please try again."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        failed = send_turn(socket, "user_text", text="Sunita Devi")
        after = send_turn(socket, "user_text", text="Yes")
    assert not effects(failed + after, "readback")
    assert not effects(failed + after, "portal_fill")


def test_replacement_photo_cannot_reuse_old_pending_pan(ws_client):
    speech = ScriptedSpeech(fields={"pan": PAN})
    agent, responses = make_agent(
        calls(function_call("read_back", names=["pan"])),
        say("Check the PAN."),
        calls(function_call("read_back", names=["pan"]), function_call("fill_portal", names=["pan"])),
        say("Enter the PAN in the secure box."),
    )
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        old, = effects(send_turn(socket, "document", **PHOTO), "readback")
        speech.fields = {"name": "Sunita Devi"}
        replacement = send_turn(socket, "document", **PHOTO)
        stale = send_turn(socket, "readback_yes", card=old["id"])
    assert {"type": "readback_cancelled", "id": old["id"]} in replacement
    assert [output.startswith("refused:") for output in results_from(responses)] == [True, True]
    assert not effects(replacement + stale, "readback") and not effects(replacement + stale, "portal_fill")
