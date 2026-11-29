"""Portal actions honour the owner's confirmation and submission boundaries."""

import base64

from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

PAN = "DEMOX0042Z"


def portal_actions(events):
    return [event["action"] for event in events if event["type"] == "portal_action"]


def test_only_owner_can_complete_submission(ws_client):
    agent, responses = make_agent(
        calls(
            function_call("submit"),
            function_call("portal_action", action="submit"),
            function_call("portal_action", action="verify_otp"),
            function_call("save_field", name="otp", value="000001"),
            function_call("fill_portal", names=["otp"]),
            function_call("portal_action", action="generate_otp"),
            function_call("save_field", name="name", value="Sunita Devi"),
            function_call("read_back", names=["name"]),
        ),
        say("Enter the OTP on the portal."),
        calls(function_call("read_back", names=["name"])),
        say("Check the name."),
        say("I can still answer questions."),
    )

    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        actions = send_turn(socket, "user_text", text="Send the OTP")
        assert portal_actions(actions) == ["generate_otp"]
        assert {"type": "portal_action", "action": "generate_otp"} in actions
        assert not any(event["type"] == "portal_fill" for event in actions)
        refused = [item["output"] for item in responses.calls[-1]["input"] if item.get("type") == "function_call_output"]
        assert all(output.startswith("refused:") for output in refused[:5])

        socket.send_json({"type": "portal_event", "event": "otp_sent"})
        verified = send_turn(socket, "portal_event", event="otp_verified", otp="654321")
        assert "verified" in responses.calls[2]["input"][-1]["content"]
        card = next(event for event in verified if event["type"] == "readback")

        socket.send_json({"type": "portal_event", "event": "otp_sent"})
        socket.send_json({"type": "portal_event", "event": "submitted", "urn": "UDYAM-MH-00-0000042"})
        assert socket.receive_json() == {"type": "readback_cancelled", "id": card["id"]}
        stale = send_turn(socket, "readback_yes", card=card["id"])
        assert not any(event["type"] in ("portal_action", "portal_fill", "assistant") for event in stale)
        assert len(responses.calls) == 4
        send_turn(socket, "user_text", text="My PIN is 421301")

    assert responses.calls[-1]["input"][-1]["content"] == "My PIN is 421301"
    for request in responses.calls:
        assert all("654321" not in str(item) for item in request["input"])
        assert all("submit" not in tool["name"] for tool in request["tools"])
        action_tool = next(tool for tool in request["tools"] if tool["name"] == "portal_action")
        actions = action_tool["parameters"]["properties"]["action"]["enum"]
        assert {"submit", "final_submit", "verify_otp"}.isdisjoint(actions)


def test_pan_validation_requires_confirmed_filled_fields(ws_client):
    regular = {"organisation_type": "Proprietary", "pan_name": "SUNITA DEVI", "pan_dob": "12/08/1986"}

    def validate_pan():
        return function_call("portal_action", action="validate_pan")

    agent, responses = make_agent(
        calls(validate_pan()),
        say("Please enter PAN details."),
        calls(
            *(function_call("save_field", name=name, value=value) for name, value in regular.items()),
            function_call("read_back", names=list(regular)),
        ),
        say("Check the PAN details."),
        calls(function_call("fill_portal", names=list(regular)), validate_pan()),
        say("The photo PAN still needs checking."),
        calls(function_call("read_back", names=["pan"])),
        say("Check the PAN."),
        calls(validate_pan()),
        say("I'll fill the PAN now."),
        calls(function_call("fill_portal", names=["pan"]), validate_pan()),
        say("Waiting for the portal."),
        calls(function_call("save_field", name="pan_name", value="SUNITA K DEVI"), validate_pan()),
        say("Check the updated name."),
        say("PAN verified on the portal."),
        say("Please tick PAN consent."),
    )
    with ws_client(agent, ScriptedSpeech(fields={"pan": PAN})) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        empty = send_turn(socket, "user_text", text="Validate PAN")
        photo = base64.b64encode(b"fake photo").decode()
        details = send_turn(socket, "document", kind="pan", b64=photo, mime="image/png")
        details_card = next(event["id"] for event in details if event["type"] == "readback")
        pending = send_turn(socket, "user_text", text="Yes", card=details_card)
        photo_pan = send_turn(socket, "user_text", text="Show the photo PAN")
        pan_card = next(event["id"] for event in photo_pan if event["type"] == "readback")
        unfilled = send_turn(socket, "user_text", text="Yes, no changes", card=pan_card)
        complete = send_turn(socket, "user_text", text="Fill the approved PAN")
        edited = send_turn(socket, "user_text", text="Name is Sunita K Devi")

        assert not portal_actions(empty + pending + unfilled + edited)
        assert portal_actions(complete) == ["validate_pan"]
        assert {event["name"]: event["value"] for event in pending if event["type"] == "portal_fill"} == regular
        assert {"type": "portal_fill", "name": "pan", "value": PAN} in complete
        assert not any(event["type"] == "portal_fill" for event in unfilled)

        send_turn(socket, "portal_event", event="pan_validated", ok=True)
        send_turn(socket, "portal_event", event="pan_validated", ok=False, code="no_consent")
        assert "validated" in responses.calls[-2]["input"][-1]["content"]
        assert "The owner needs to give PAN consent on the portal." in responses.calls[-1]["input"][-1]["content"]

        before = len(responses.calls)
        send_turn(socket, "portal_event", event="pan_validated", id="malformed")
        error = socket.receive_json()
        assert error["type"] == "error" and error["id"] == "malformed"
        assert len(responses.calls) == before
