"""Phase C: input boxes and tap options, the card policy, grouped cards, PIN lookup and IFSC."""

import pytest

from app.agent import instructions
from app.pin import book, find_pin
from tests.conftest import calls, function_call, make_agent, say, send_turn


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


def test_spoken_yes_no_answer_needs_no_card(ws_client):
    agent, _ = make_agent(calls(function_call("save_field", name="divyang", value="No")), say("ठीक है।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="nahi, divyang nahi hoon")
    assert {"type": "portal_fill", "name": "divyang", "value": "No"} in events and not of(events, "readback")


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
        calls(function_call("save_field", name="state", value="Gujarat")),
        calls(function_call("read_back", names=["state"])), say("Gujarat, sahi?"),
        ask("pin"), say("PIN code?"), say("Ek baar check karte hain."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        card = of(send_turn(socket, "user_text", text="Gujarat"), "readback")[0]
        box = of(send_turn(socket, "readback_yes", card=card["id"]), "input_box")[0]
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
