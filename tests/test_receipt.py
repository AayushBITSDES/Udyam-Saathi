"""The privacy receipt (`privacy_receipt`): after Submit, or from the menu at any time, counts of what reached
the AI and what was kept from it. Counts and ID kinds only, never a value."""

import asyncio
import base64

import pytest

from app.fields import document_note
from app.session import Session
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

AADHAAR = "234567890124"
PAN = "ABCDE1234F"
PHOTO = base64.b64encode(b"fake photo").decode()
ACCOUNT = "50100123456789"
ADDRESS = f"Shop 4, Near {ACCOUNT} MG Road, Pune PIN 411001"


def receipt(socket):
    socket.send_json({"type": "privacy_receipt"})
    event = socket.receive_json()
    assert event["type"] == "privacy_receipt"
    return event


def test_a_fresh_conversation_has_sent_nothing(ws_client):
    agent, _ = make_agent()
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        assert receipt(socket) == {
            "type": "privacy_receipt", "model_messages": 0, "ids_hidden": 0, "vault": [], "photos": 0,
        }


def test_secure_entries_stay_in_the_vault_and_an_id_typed_in_chat_is_counted_as_masked(ws_client):
    agent, responses = make_agent(say("Aadhaar mil gaya."), say("Theek hai."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value=AADHAAR)
        send_turn(socket, "user_text", text=f"mera aadhaar {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]} hai")
        event = receipt(socket)
    assert event["model_messages"] == 2 and event["ids_hidden"] == 1 and event["vault"] == ["aadhaar"]
    assert AADHAAR[-4:] not in str(event)
    assert AADHAAR not in str([call["input"] for call in responses.calls])  # The count matches what was masked.


def test_a_value_in_tool_arguments_or_results_is_counted(ws_client):
    agent, _ = make_agent(
        calls(function_call("save_field", name="business_name", value=f"Shop {PAN}")),
        say("Theek hai."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="pan", value=PAN)  # The model answers with a tool call.
        event = receipt(socket)
    assert event["vault"] == ["pan"] and event["model_messages"] == 1
    assert event["ids_hidden"] == 1  # The PAN in the refused tool arguments.


def test_a_photo_is_counted_and_its_id_kept_from_the_ai(ws_client):
    agent, responses = make_agent(say("Photo se PAN mila, check kar lijiye."))
    with ws_client(agent, ScriptedSpeech(fields={"pan": PAN, "name": "Sunita Devi"})) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "document", kind="pan", b64=PHOTO, mime="image/png")
        event = receipt(socket)
    assert event["photos"] == 1 and event["vault"] == ["pan"] and event["ids_hidden"] == 1
    assert PAN not in str(responses.calls[0]["input"])


def test_submit_brings_the_receipt_after_the_certificate(ws_client):
    agent, _ = make_agent(say("Namaste!"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text="namaste")
        socket.send_json({"type": "portal_event", "event": "submitted"})
        event = socket.receive_json()
    assert event == {"type": "privacy_receipt", "model_messages": 1, "ids_hidden": 0, "vault": [], "photos": 0}


def test_with_no_key_nothing_reaches_an_ai(ws_client):
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text=f"aadhaar {AADHAAR}")
        assert receipt(socket)["model_messages"] == 0


def test_new_conversation_starts_a_new_receipt(ws_client):
    agent, _ = make_agent(say("Namaste!"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value=AADHAAR)
        socket.send_json({"type": "reset"})
        assert socket.receive_json() == {"type": "reset_done"}
        assert receipt(socket) == {
            "type": "privacy_receipt", "model_messages": 0, "ids_hidden": 0, "vault": [], "photos": 0,
        }


@pytest.mark.parametrize(("kind", "fields", "hidden"), [
    ("pan", {"pan": PAN, "address": ADDRESS}, 2),  # The PAN read into the vault and the account in the address.
    ("passbook", {"bank_account": ACCOUNT, "address": ADDRESS}, 1),  # The same account, counted once.
])
def test_an_account_number_hidden_in_photo_text_is_counted(kind, fields, hidden):
    async def scenario():
        session = Session()

        async def send(_event):
            pass

        return session, await document_note(session, send, kind, fields)

    session, note = asyncio.run(scenario())
    assert "[BANK ACCOUNT HIDDEN]" in note and ACCOUNT not in note
    assert session.ids_hidden == hidden


def test_a_message_counts_only_once_a_request_to_the_ai_starts():
    agent, responses = make_agent(say("Namaste!"))

    async def scenario():
        session = Session()

        async def send(event):
            if event["type"] == "ai_view":
                raise ConnectionError("The page went away.")

        with pytest.raises(ConnectionError):
            await agent.turn(session, send, "namaste")
        return session

    session = asyncio.run(scenario())
    assert responses.calls == [] and session.model_messages == 0


def test_a_portal_event_the_ai_is_told_about_counts_as_a_turn(ws_client):
    agent, responses = make_agent(say("PAN theek hai."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "portal_event", event="pan_validated", ok=True)
        event = receipt(socket)
    assert len(responses.calls) == 1 and event["model_messages"] == 1


def test_the_receipt_lists_what_the_box_holds_now_and_a_dropped_value_stays_masked():
    async def scenario():
        session = Session()

        async def send(_event):
            pass

        await document_note(session, send, "pan", {"pan": PAN})
        staged = session.receipt()["vault"]
        await document_note(session, send, "pan", {})  # An unreadable replacement drops the staged PAN.
        return session, staged

    session, staged = asyncio.run(scenario())
    assert staged == ["pan"] and session.receipt()["vault"] == []
    assert session.mask_vault(f"PAN {PAN}") != f"PAN {PAN}"
